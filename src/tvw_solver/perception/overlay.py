"""Overlay rendering and JSON output for a grid detection (the first step of annotated captures).

`render_overlay` draws the fitted lattice and the board region on a copy of the frame. The
drawing itself is OpenCV (``cv2.line``/``cv2.polylines``); the geometry comes from the model.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from tvw_solver.perception import filters, lattice
from tvw_solver.perception.models import GridModel, GridNotFound

LATTICE_RGB = (0, 255, 255)
REGION_RGB = (255, 64, 255)
ORIGIN_RGB = (255, 255, 0)


def render_overlay(
    image: filters.RgbArray, model: GridModel, thickness: int = 1
) -> filters.RgbArray:
    """A copy of ``image`` (RGB) with the lattice lines (cyan) and region outline (magenta).

    Lines are drawn over the matched u and v range only. Cell (0, 0) is outlined in yellow.
    """
    out = np.ascontiguousarray(
        image.copy() if image.ndim == 3 else np.repeat(image[:, :, None], 3, 2)
    )
    h = np.asarray(model.homography, dtype=np.float64)
    u0, u1, v0, v1 = model.region_uv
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
    region = np.round(np.asarray(model.region)).astype(np.int32).reshape(-1, 1, 2)
    cv2.polylines(out, [region], True, REGION_RGB, thickness + 1, cv2.LINE_AA)
    cell = lattice.apply_homography(h, np.array([[0, 0], [1, 0], [1, 1], [0, 1]], dtype=np.float64))
    cv2.polylines(
        out, [np.round(cell).astype(np.int32).reshape(-1, 1, 2)], True, ORIGIN_RGB, thickness + 1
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
