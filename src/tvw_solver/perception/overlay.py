"""Overlay rendering and JSON output for a grid detection (the first step of annotated captures).

`render_overlay` draws the fitted lattice and the board region on a copy of the frame, and
`render_board_overlay` the same in board coordinates with (u, v) labels, and
`render_cell_overlay` each classified cell's class and confidence. The drawing itself is
OpenCV (``cv2.line``/``cv2.polylines``/``cv2.putText``); the geometry comes from the model.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from numpy.typing import NDArray

from tvw_solver.perception import filters, lattice
from tvw_solver.perception.calibration import FrameCalibration
from tvw_solver.perception.cells import UNKNOWN, CellClassification
from tvw_solver.perception.models import GridModel, GridNotFound

LATTICE_RGB = (0, 255, 255)
REGION_RGB = (255, 64, 255)
ORIGIN_RGB = (255, 255, 0)
LABEL_RGB = (255, 160, 0)
LABEL_SCALE = 0.4


def render_overlay(
    image: filters.RgbArray, model: GridModel, thickness: int = 1
) -> filters.RgbArray:
    """A copy of ``image`` (RGB) with the lattice lines (cyan) and region outline (magenta).

    Lines are drawn over the matched u and v range only. Cell (0, 0) is outlined in yellow.
    """
    return draw_lattice(
        image,
        np.asarray(model.homography, dtype=np.float64),
        model.region_uv,
        model.region,
        thickness,
    )


def draw_lattice(
    image: filters.RgbArray,
    h: lattice.Matrix,
    region_uv: tuple[int, int, int, int],
    region: tuple[tuple[float, float], ...],
    thickness: int = 1,
) -> filters.RgbArray:
    """`render_overlay` on a bare homography: lines over ``region_uv``, hull, cell (0, 0)."""
    out = np.ascontiguousarray(
        image.copy() if image.ndim == 3 else np.repeat(image[:, :, None], 3, 2)
    )
    u0, u1, v0, v1 = region_uv
    segments: list[tuple[tuple[float, float], tuple[float, float]]] = []
    for u in range(u0, u1 + 1):
        segments.append(((u, v0), (u, v1)))
    for v in range(v0, v1 + 1):
        segments.append(((u0, v), (u1, v)))
    for a, b in segments:
        p = lattice.apply_homography(h, np.array([a, b], dtype=np.float64))
        q = np.round(p).astype(np.int32)
        cv2.line(
            out,
            tuple(int(c) for c in q[0]),
            tuple(int(c) for c in q[1]),
            LATTICE_RGB,
            thickness,
            cv2.LINE_AA,
        )
    hull = np.round(np.asarray(region)).astype(np.int32).reshape(-1, 1, 2)
    cv2.polylines(out, [hull], True, REGION_RGB, thickness + 1, cv2.LINE_AA)
    cell = lattice.apply_homography(h, np.array([[0, 0], [1, 0], [1, 1], [0, 1]], dtype=np.float64))
    cv2.polylines(
        out, [np.round(cell).astype(np.int32).reshape(-1, 1, 2)], True, ORIGIN_RGB, thickness + 1
    )
    return out


def render_board_overlay(
    image: filters.RgbArray, frame: FrameCalibration, stride: int = 5, thickness: int = 1
) -> filters.RgbArray:
    """The lattice in board coordinates, with board (u, v) written in a sparse set of cells.

    Board cell (0, 0) is outlined in yellow (the reference frame's lattice origin), and every
    cell whose board u and v are multiples of ``stride`` and whose centre lies in the board
    region is outlined in orange and labelled "u,v". The labelled cells are the same board
    cells in every frame of a session, so a mis-registered frame shows labels on the wrong
    ground when its overlay is compared with another frame's.
    """
    h = frame.board_to_screen_matrix
    out = draw_lattice(image, h, frame.region_board, frame.region, thickness)
    u0, u1, v0, v1 = frame.region_board
    hull = np.asarray(frame.region, dtype=np.float64)
    first_u = -(-u0 // stride) * stride
    first_v = -(-v0 // stride) * stride
    for u in range(first_u, u1, stride):
        for v in range(first_v, v1, stride):
            centre = lattice.apply_homography(h, np.array([[u + 0.5, v + 0.5]]))
            if not lattice.inside_polygon(hull, centre)[0]:
                continue
            corners = lattice.apply_homography(
                h, np.array([[u, v], [u + 1, v], [u + 1, v + 1], [u, v + 1]], dtype=np.float64)
            )
            cv2.polylines(
                out,
                [np.round(corners).astype(np.int32).reshape(-1, 1, 2)],
                True,
                LABEL_RGB,
                thickness + 1,
                cv2.LINE_AA,
            )
            text = f"{u},{v}"
            (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, LABEL_SCALE, 1)
            org = (int(round(centre[0, 0] - tw / 2)), int(round(centre[0, 1] + th / 2)))
            cv2.putText(
                out, text, org, cv2.FONT_HERSHEY_SIMPLEX, LABEL_SCALE, (0, 0, 0), 3, cv2.LINE_AA
            )
            cv2.putText(
                out, text, org, cv2.FONT_HERSHEY_SIMPLEX, LABEL_SCALE, LABEL_RGB, 1, cv2.LINE_AA
            )
    return out


# Cell classes: colour and the short tag written in large cells.
CELL_STYLE: dict[str, tuple[tuple[int, int, int], str]] = {
    "plain-ground": ((80, 220, 80), "G"),
    "padlock-tile": ((60, 140, 255), "P"),
    "red-tile": ((255, 60, 60), "R"),
    "dark-terrain": ((170, 80, 255), "D"),
    "object": ((255, 170, 0), "O"),
    UNKNOWN: ((200, 200, 200), "?"),
}
CELL_TEXT_MIN_PX = 28.0  # cells smaller than this on screen get no text


def render_cell_overlay(
    image: filters.RgbArray, result: CellClassification, alpha: float = 0.35
) -> filters.RgbArray:
    """A copy of ``image`` with each classified cell tinted by its class (unknown: outline only)
    and, where the cell is large enough, a tag and the confidence ("O 0.82"). A legend is drawn
    in the top-left corner."""
    out = np.ascontiguousarray(image.copy())
    layer = out.copy()
    polys = []
    for o in result.observations:
        colour, _ = CELL_STYLE.get(o.label, CELL_STYLE[UNKNOWN])
        poly = np.round(np.asarray(o.polygon)).astype(np.int32).reshape(-1, 1, 2)
        polys.append((o, poly, colour))
        if o.label != UNKNOWN:
            cv2.fillPoly(layer, [poly], colour, cv2.LINE_AA)
    out = np.ascontiguousarray(cv2.addWeighted(layer, alpha, out, 1.0 - alpha, 0.0))
    for o, poly, colour in polys:
        cv2.polylines(out, [poly], True, colour, 1, cv2.LINE_AA)
        p = np.asarray(o.polygon, dtype=np.float64)
        size = float(np.sqrt(abs(_shoelace(p))))
        if size < CELL_TEXT_MIN_PX:
            continue
        _, tag = CELL_STYLE.get(o.label, CELL_STYLE[UNKNOWN])
        text = f"{tag} {o.confidence:.2f}"
        centre = p.mean(axis=0)
        (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.35, 1)
        org = (int(round(centre[0] - tw / 2)), int(round(centre[1] + th / 2)))
        cv2.putText(out, text, org, cv2.FONT_HERSHEY_SIMPLEX, 0.35, (0, 0, 0), 3, cv2.LINE_AA)
        cv2.putText(out, text, org, cv2.FONT_HERSHEY_SIMPLEX, 0.35, colour, 1, cv2.LINE_AA)
    _legend(out)
    return out


def _shoelace(p: NDArray[np.float64]) -> float:
    x, y = p[:, 0], p[:, 1]
    return 0.5 * float((x * np.roll(y, -1)).sum() - (y * np.roll(x, -1)).sum())


def _legend(out: filters.RgbArray) -> None:
    x, y = 110, 90
    cv2.rectangle(out, (x - 6, y - 14), (x + 150, y + 16 * len(CELL_STYLE) - 6), (0, 0, 0), -1)
    for i, (name, (colour, tag)) in enumerate(CELL_STYLE.items()):
        cv2.putText(
            out,
            f"{tag} {name}",
            (x, y + 16 * i),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.4,
            colour,
            1,
            cv2.LINE_AA,
        )


@dataclass(frozen=True)
class WrittenArtefacts:
    json_path: Path
    overlay_path: Path | None


def write_result(
    result: GridModel | GridNotFound,
    out_dir: Path,
    stem: str,
    overlay_base: filters.RgbArray | None,
    raw_frame: Path | None,
) -> WrittenArtefacts:
    """Write ``<stem>.grid.json`` and, for a found grid, ``<stem>.grid-overlay.png``.

    The JSON carries the model or the refusal, plus the raw frame's path (``raw_frame``) and the
    overlay's file name, so the annotation can always be traced back to the unannotated frame.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    payload: dict[str, Any] = result.to_dict()
    payload["raw_frame"] = None if raw_frame is None else str(raw_frame)
    overlay_path: Path | None = None
    if isinstance(result, GridModel) and overlay_base is not None:
        overlay_path = out_dir / f"{stem}.grid-overlay.png"
        filters.save_rgb(overlay_path, render_overlay(overlay_base, result))
    payload["overlay"] = None if overlay_path is None else overlay_path.name
    json_path = out_dir / f"{stem}.grid.json"
    json_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return WrittenArtefacts(json_path, overlay_path)


@dataclass(frozen=True)
class CropBox:
    """The frame pixels a cell crop covers, [x0, x1) x [y0, y1), and its output size."""

    x0: int
    y0: int
    x1: int
    y1: int
    width: int
    height: int

    def to_crop(self, points: Any) -> list[tuple[float, float]]:
        """Frame pixels to crop pixels."""
        sx = self.width / (self.x1 - self.x0)
        sy = self.height / (self.y1 - self.y0)
        return [(float((x - self.x0) * sx), float((y - self.y0) * sy)) for x, y in points]


def cell_crop_box(
    frame: FrameCalibration,
    u: int,
    v: int,
    pad: float = 0.5,
    size: int = 128,
    polygon: Any = None,
) -> CropBox:
    """The box of `render_cell_crop`. Without ``polygon``: the screen bounding box of the flat
    cell grown by ``pad`` cells on every side. With ``polygon`` (the cell's 4 drawn corners,
    `cell_geometry`): its bounding box grown about its centre by the same factor, 1 + 2 pad."""
    if polygon is None:
        c = np.array(
            [
                [u - pad, v - pad],
                [u + 1 + pad, v - pad],
                [u + 1 + pad, v + 1 + pad],
                [u - pad, v + 1 + pad],
            ]
        )
        pts = lattice.apply_homography(frame.board_to_screen_matrix, c)
        lo, hi = pts.min(axis=0), pts.max(axis=0)
    else:
        p = np.asarray(polygon, dtype=np.float64)
        mid = 0.5 * (p.min(axis=0) + p.max(axis=0))
        half = 0.5 * (p.max(axis=0) - p.min(axis=0)) * (1 + 2 * pad)
        lo, hi = mid - half, mid + half
    x0, y0 = np.floor(lo).astype(int)
    x1, y1 = np.ceil(hi).astype(int)
    if x0 < 0 or y0 < 0 or x1 > frame.width or y1 > frame.height or x1 - x0 < 2 or y1 - y0 < 2:
        raise ValueError(f"cell ({u}, {v}) is not inside frame {frame.frame_id!r}")
    scale = size / max(x1 - x0, y1 - y0)
    return CropBox(
        int(x0), int(y0), int(x1), int(y1),
        max(1, round((x1 - x0) * scale)), max(1, round((y1 - y0) * scale)),
    )  # fmt: skip


def render_cell_crop(
    image: filters.RgbArray,
    frame: FrameCalibration,
    u: int,
    v: int,
    pad: float = 0.5,
    size: int = 128,
    polygon: Any = None,
) -> filters.RgbArray:
    """An upright crop of board cell (u, v) (`cell_crop_box`), scaled so its longer side is
    ``size`` px.

    Raises ``ValueError`` if the cell (with its padding) does not lie inside the frame.
    """
    box = cell_crop_box(frame, u, v, pad, size, polygon)
    h, w = image.shape[:2]
    if box.x1 > w or box.y1 > h:
        raise ValueError(f"cell ({u}, {v}) is not inside frame {frame.frame_id!r}")
    crop = image[box.y0 : box.y1, box.x0 : box.x1]
    return filters.resize_rgb(crop, box.width, box.height)
