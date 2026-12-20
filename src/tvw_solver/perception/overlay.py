"""Overlay rendering and JSON output for a grid detection (the first step of annotated captures).

`render_overlay` draws the fitted lattice and the board region on a copy of the frame, and
`render_board_overlay` the same in board coordinates with (u, v) labels. The drawing itself is
OpenCV (``cv2.line``/``cv2.polylines``/``cv2.putText``); the geometry comes from the model.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from tvw_solver.perception import filters, lattice
from tvw_solver.perception.calibration import FrameCalibration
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
