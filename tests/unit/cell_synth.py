"""Synthetic boards for cell-classification tests: every board cell is painted with the look of a
known class in board space, then warped into a frame through a known board-to-screen homography.

The looks only echo the kinds of difference measured in EXP-007 (flat versus textured, hue,
brightness); they are not meant to look like the game.
"""

from __future__ import annotations

import cv2
import numpy as np
from grid_synth import HEIGHT, WIDTH, true_homography
from numpy.typing import NDArray

from tvw_solver.perception import FrameCalibration
from tvw_solver.perception.cells import CellClassifierConfig
from tvw_solver.perception.filters import content_hash

PX = 24  # texture pixels per cell
EXTENT = 12  # the board covers cells -EXTENT .. EXTENT-1 on both axes
LOOKS = ("plain-ground", "padlock-tile", "red-tile", "dark-terrain", "object")

SYNTH_CELLS = CellClassifierConfig(
    margin_top=8, margin_bottom=8, margin_left=8, margin_right=8, min_cell_px=8.0
)


def _paint(tex: NDArray[np.float32], look: str, rng: np.random.Generator) -> None:
    h, w = tex.shape[:2]
    if look == "plain-ground":
        tex[:] = (95, 100, 85)
    elif look == "padlock-tile":
        tex[:] = (80, 70, 150)
        cv2.rectangle(tex, (w // 3, h // 3), (2 * w // 3, 2 * h // 3), (140, 130, 200), 1)
    elif look == "red-tile":
        tex[:] = (170, 70, 70)
    elif look == "dark-terrain":
        tex[:] = (35, 30, 60)
    elif look == "object":
        tex[:] = (60, 60, 90)
        for _ in range(6):
            x, y = (int(c) for c in rng.integers(0, w - 4, 2))
            colour = tuple(float(c) for c in rng.uniform(20, 240, 3))
            cv2.rectangle(tex, (x, y), (x + int(rng.integers(2, 8)), y + 4), colour, -1)
    elif look == "yellow":  # not a class: must come out unknown
        tex[:] = (240, 230, 40)
    else:
        raise ValueError(look)
    tex += rng.normal(0.0, 1.5, tex.shape).astype(np.float32)


def layout(seed: int) -> dict[tuple[int, int], str]:
    """A random class per board cell."""
    rng = np.random.default_rng(seed)
    return {
        (u, v): LOOKS[int(rng.integers(0, len(LOOKS)))]
        for u in range(-EXTENT, EXTENT)
        for v in range(-EXTENT, EXTENT)
    }


def render(
    cells: dict[tuple[int, int], str], seed: int, homography: NDArray[np.float64] | None = None
) -> tuple[NDArray[np.uint8], FrameCalibration]:
    """The frame (RGB uint8, WIDTH x HEIGHT) and a FrameCalibration with that homography."""
    rng = np.random.default_rng(seed)
    size = 2 * EXTENT * PX
    tex = np.zeros((size, size, 3), np.float32)
    for (u, v), look in cells.items():
        x0, y0 = (u + EXTENT) * PX, (v + EXTENT) * PX
        _paint(tex[y0 : y0 + PX, x0 : x0 + PX], look, rng)
    tex_u8 = np.clip(tex, 0, 255).astype(np.uint8)
    h = true_homography() if homography is None else homography
    s = 1.0 / PX
    tex_to_board = np.array([[s, 0.0, -EXTENT], [0.0, s, -EXTENT], [0.0, 0.0, 1.0]])
    img = cv2.warpPerspective(
        tex_u8, h @ tex_to_board, (WIDTH, HEIGHT), flags=cv2.INTER_AREA, borderValue=(0, 0, 0)
    )
    img = np.ascontiguousarray(img, dtype=np.uint8)
    frame = FrameCalibration(
        frame_id=f"synth-{seed}",
        path=None,
        content_hash=content_hash(img),
        width=WIDTH,
        height=HEIGHT,
        lattice_homography=tuple(tuple(float(c) for c in r) for r in h),
        offset=(0, 0),
        region=((0.0, 0.0), (float(WIDTH), 0.0), (float(WIDTH), float(HEIGHT))),
        region_lattice=(-EXTENT, EXTENT, -EXTENT, EXTENT),
        registered_against=None,
        registration=None,
        grid_points=0,
        grid_rms_px=0.0,
    )
    return img, frame
