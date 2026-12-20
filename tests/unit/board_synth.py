"""Synthetic boards for calibration tests: a textured ground plane with the grid drawn on it,
seen through a known board-to-screen homography, so a pan or zoom has an exact answer.

Board (u, v) are the true lattice coordinates. The texture is defined in board coordinates and
warped into each frame, so it moves with the grid exactly as ground scenery does under a camera
that pans or zooms over a flat board. The grid lines and crossing marks come from `grid_synth`.
"""

from __future__ import annotations

import cv2
import numpy as np
from grid_synth import HEIGHT, WIDTH, crossing_coverage, line_coverage, to_rgb, true_homography
from numpy.typing import NDArray

from tvw_solver.perception import CalibrationConfig, lattice

PX_PER_CELL = 12  # texture resolution in board space
EXTENT = 60  # the texture covers board cells -EXTENT .. EXTENT on both axes


SYNTH_CALIBRATION: dict[str, object] = {
    "margin_top": 8,
    "margin_bottom": 8,
    "margin_left": 8,
    "margin_right": 8,
    # A 480 x 360 frame holds about a ninth of the game frame's area, so fewer features and
    # proportionally lower count thresholds (the defaults are for 1440 x 1080).
    "orb_features": 1500,
    "min_inliers": 30,
    "min_supporting": 30,
}


def calib_config(**overrides: object) -> CalibrationConfig:
    return CalibrationConfig.from_dict({**SYNTH_CALIBRATION, **overrides})


def _texture_to_board() -> NDArray[np.float64]:
    """Texture pixel (x, y) -> board (u, v)."""
    s = 1.0 / PX_PER_CELL
    return np.array([[s, 0.0, -EXTENT], [0.0, s, -EXTENT], [0.0, 0.0, 1.0]])


def scenery(seed: int) -> NDArray[np.float32]:
    """Random shapes in board space: unique, corner-rich ground detail for feature matching."""
    rng = np.random.default_rng(seed)
    size = 2 * EXTENT * PX_PER_CELL
    tex = np.full((size, size), 110.0, np.float32)
    for _ in range(2500):
        grey = float(rng.uniform(80, 145))
        x, y = (int(c) for c in rng.integers(0, size, 2))
        r = int(rng.integers(3, 14))
        if rng.random() < 0.5:
            cv2.rectangle(tex, (x, y), (x + r, y + int(rng.integers(3, 14))), grey, -1)
        else:
            cv2.circle(tex, (x, y), r // 2 + 1, grey, -1)
    return np.asarray(cv2.GaussianBlur(tex, (0, 0), 1.0), dtype=np.float32)


def periodic_scenery() -> NDArray[np.float32]:
    """The same pattern in every cell: a repeating texture with no unique detail."""
    cell = np.full((PX_PER_CELL, PX_PER_CELL), 110.0, np.float32)
    # Kept faint: at 25 grey levels the repeating blobs outvote the grid lines in detect_grid.
    cv2.circle(cell, (4, 5), 2, 125.0, -1)
    cv2.circle(cell, (8, 8), 1, 119.0, -1)
    reps = 2 * EXTENT
    tiled = np.tile(cell, (reps, reps))
    return np.asarray(cv2.GaussianBlur(tiled, (0, 0), 0.7), dtype=np.float32)


def board_frame(
    texture: NDArray[np.float32],
    board_to_screen: NDArray[np.float64],
    line_contrast: float = 3.0,
    crossing_contrast: float = 14.0,
    noise_seed: int = 0,
) -> NDArray[np.uint8]:
    """The board seen through ``board_to_screen``, with the grid drawn and 1 grey level noise."""
    m = board_to_screen @ _texture_to_board()
    ground = cv2.warpPerspective(
        texture, m, (WIDTH, HEIGHT), flags=cv2.INTER_LINEAR, borderValue=110.0
    )
    img = np.asarray(ground, dtype=np.float32)
    img = img - line_contrast * line_coverage(board_to_screen)
    img = img - crossing_contrast * crossing_coverage(board_to_screen)
    noise = np.random.default_rng(noise_seed).normal(0.0, 1.0, (HEIGHT, WIDTH))
    return to_rgb(np.asarray(img + noise, dtype=np.float32))


def base_view() -> NDArray[np.float64]:
    return true_homography(step=26.0, angle_deg=40.0, persp=1.5e-3)


def panned(h: NDArray[np.float64], du: float, dv: float) -> NDArray[np.float64]:
    """The camera moved over the board: board (u, v) is now drawn where (u + du, v + dv) was."""
    t = np.array([[1.0, 0.0, du], [0.0, 1.0, dv], [0.0, 0.0, 1.0]])
    return np.asarray(h @ t, dtype=np.float64)


def zoomed(h: NDArray[np.float64], factor: float) -> NDArray[np.float64]:
    """Screen scaled by ``factor`` about the frame centre."""
    cx, cy = WIDTH / 2, HEIGHT / 2
    z = np.array([[factor, 0.0, cx * (1 - factor)], [0.0, factor, cy * (1 - factor)], [0, 0, 1.0]])
    return np.asarray(z @ h, dtype=np.float64)


def lattice_shift(detected: NDArray[np.float64], truth: NDArray[np.float64]) -> tuple[int, int]:
    """Integer c with detected lattice = board + c, checked to be a pure integer translation."""
    probe = np.array([[0.0, 0.0], [3.0, 1.0], [-2.0, 4.0]])
    q = lattice.apply_homography(np.linalg.inv(detected), lattice.apply_homography(truth, probe))
    diff = q - probe
    c = np.round(diff[0])
    assert np.allclose(diff, c, atol=0.05), f"detected lattice is not a translation: {diff}"
    return int(c[0]), int(c[1])
