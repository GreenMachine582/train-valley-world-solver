"""Synthetic frames for grid-detection tests: a projected square lattice of faint dark lines
over textured noise, with optional shading blobs, occlusion and camera shift.

The parameters echo the EXP-003 measurements (lines about 1-2 grey levels darker than the cells
beside them, diagonal families at about +-40 degrees, pitch growing down the screen), but the
frames are not meant to look like the game.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np
from numpy.typing import NDArray

from tvw_solver.perception import GridDetectionConfig

WIDTH, HEIGHT = 480, 360
PAD = 40  # background canvas margin, so the camera can be shifted


def true_homography(
    step: float = 24.0, angle_deg: float = 40.0, persp: float = 2.0e-3
) -> NDArray[np.float64]:
    """Grid (u, v) -> pixels. u runs down-right, v up-right; pitch grows down the screen."""
    c, s = np.cos(np.radians(angle_deg)), np.sin(np.radians(angle_deg))
    return np.array(
        [
            [step * c, step * c, WIDTH / 2],
            [step * s, -step * s, HEIGHT / 2],
            [-persp, persp, 1.0],
        ]
    )


def synth_config() -> GridDetectionConfig:
    return GridDetectionConfig(margin_top=8, margin_bottom=8, margin_left=8, margin_right=8)


@dataclass(frozen=True)
class Scene:
    seed: int = 0
    texture: float = 6.0  # smooth background variation (grey levels)
    noise: float = 1.0  # per-pixel noise (grey levels)
    line_contrast: float = 2.0  # darkening at a line's centre (grey levels)
    # Extra darkening of the short "x" marks at line crossings. EXP-003 measured crossings about
    # 11-20 grey levels darker than the cells in the pair differences, lines only 1-2.
    crossing_contrast: float = 10.0
    blobs: int = 4  # dark shading blobs that appear only with the grid


def background(scene: Scene, dx: float = 0.0, dy: float = 0.0) -> NDArray[np.float32]:
    """Textured noise, the same for every frame of a scene, seen through a camera shift."""
    rng = np.random.default_rng(scene.seed)
    h, w = HEIGHT + 2 * PAD, WIDTH + 2 * PAD
    blurred = cv2.GaussianBlur(rng.normal(0, 1, (h, w)).astype(np.float32), (0, 0), 6)
    smooth = np.asarray(blurred, dtype=np.float32)
    smooth = smooth * np.float32(scene.texture / max(float(smooth.std()), 1e-6))
    fine = rng.normal(0, scene.noise, (h, w)).astype(np.float32)
    canvas = (110.0 + smooth + fine).astype(np.float32)
    m = np.array([[1.0, 0.0, dx - PAD], [0.0, 1.0, dy - PAD]])
    out = cv2.warpAffine(canvas, m, (WIDTH, HEIGHT), flags=cv2.INTER_LINEAR)
    return np.asarray(out, dtype=np.float32)


def _supersample(ss: int) -> NDArray[np.float64]:
    """Pixel coordinates -> supersampled ones, so pixel centres map to their block centres."""
    c = (ss - 1) / 2
    return np.array([[ss, 0.0, c], [0.0, ss, c], [0.0, 0.0, 1.0]])


def line_coverage(h: NDArray[np.float64], supersample: int = 4) -> NDArray[np.float32]:
    """Anti-aliased 1 px lattice lines, rendered at ``supersample`` x and averaged down."""
    ss = supersample
    big = np.zeros((HEIGHT * ss, WIDTH * ss), np.uint8)
    hs = _supersample(ss) @ h
    r = 40
    for k in range(-r, r + 1):
        for a, b in (((k, -r), (k, r)), ((-r, k), (r, k))):
            p = np.array([a, b], dtype=np.float64)
            q = p @ hs[:, :2].T + hs[:, 2]
            q = q[:, :2] / q[:, 2:3]
            if not np.all(np.isfinite(q)):
                continue
            ok, p1, p2 = cv2.clipLine(
                (0, 0, WIDTH * ss, HEIGHT * ss),
                tuple(int(v) for v in q[0]),
                tuple(int(v) for v in q[1]),
            )
            if ok:
                cv2.line(big, p1, p2, 255, ss, cv2.LINE_8)
    small = cv2.resize(
        big.astype(np.float32) / 255.0, (WIDTH, HEIGHT), interpolation=cv2.INTER_AREA
    )
    return np.asarray(small, dtype=np.float32)


def crossing_coverage(
    h: NDArray[np.float64], arm: float = 0.12, supersample: int = 4
) -> NDArray[np.float32]:
    """Short 1 px "x" marks centred on each lattice point, ``arm`` cells long each way."""
    ss = supersample
    big = np.zeros((HEIGHT * ss, WIDTH * ss), np.uint8)
    hs = _supersample(ss) @ h
    r = 40
    for u in range(-r, r + 1):
        for v in range(-r, r + 1):
            for d in ((arm, 0.0), (0.0, arm)):
                p = np.array([[u - d[0], v - d[1]], [u + d[0], v + d[1]]], dtype=np.float64)
                q = p @ hs[:, :2].T + hs[:, 2]
                q = q[:, :2] / q[:, 2:3]
                if not np.all(np.isfinite(q)) or np.abs(q).max() > 1e6:
                    continue
                ok, p1, p2 = cv2.clipLine(
                    (0, 0, WIDTH * ss, HEIGHT * ss),
                    tuple(int(c) for c in q[0]),
                    tuple(int(c) for c in q[1]),
                )
                if ok:
                    cv2.line(big, p1, p2, 255, ss, cv2.LINE_8)
    small = cv2.resize(
        big.astype(np.float32) / 255.0, (WIDTH, HEIGHT), interpolation=cv2.INTER_AREA
    )
    return np.asarray(small, dtype=np.float32)


def blobs(scene: Scene) -> NDArray[np.float32]:
    """Large dark ellipses (like hills shaded dark in build mode)."""
    rng = np.random.default_rng(scene.seed + 1000)
    out = np.zeros((HEIGHT, WIDTH), np.float32)
    for _ in range(scene.blobs):
        centre = (int(rng.uniform(0, WIDTH)), int(rng.uniform(0, HEIGHT)))
        axes = (int(rng.uniform(20, 60)), int(rng.uniform(15, 45)))
        cv2.ellipse(out, centre, axes, float(rng.uniform(0, 180)), 0, 360, 25.0, -1)
    return np.asarray(cv2.GaussianBlur(out, (0, 0), 3), dtype=np.float32)


def to_rgb(gray: NDArray[np.float32]) -> NDArray[np.uint8]:
    g = np.clip(np.round(gray), 0, 255).astype(np.uint8)
    return np.repeat(g[:, :, None], 3, axis=2)


def grid_frame(
    scene: Scene,
    h: NDArray[np.float64] | None = None,
    occlude: float = 0.0,
) -> NDArray[np.uint8]:
    """A frame with the grid lines and shading; ``occlude`` covers that fraction on the right."""
    hh = true_homography() if h is None else h
    img = background(scene) - scene.line_contrast * line_coverage(hh) - blobs(scene)
    if scene.crossing_contrast:
        img -= scene.crossing_contrast * crossing_coverage(hh)
    if occlude > 0:
        x0 = int(round(WIDTH * (1 - occlude)))
        img[:, x0:] = 90.0
    return to_rgb(img)


def plain_frame(scene: Scene, dx: float = 0.0, dy: float = 0.0) -> NDArray[np.uint8]:
    """The same scene without grid lines or shading, optionally with the camera shifted."""
    return to_rgb(background(scene, dx, dy))


def reprojection_error(
    detected: NDArray[np.float64], region: NDArray[np.float64], truth: NDArray[np.float64]
) -> tuple[float, NDArray[np.float64]]:
    """Max px distance from each detected lattice point inside ``region`` to the true lattice,
    and the mean step (du, dv) in true grid units of the detected u axis (should be +-unit)."""
    from tvw_solver.perception import lattice

    u, v = np.meshgrid(np.arange(-5, 80), np.arange(-5, 80))
    g = np.stack([u.ravel(), v.ravel()], axis=1).astype(np.float64)
    p = lattice.apply_homography(detected, g)
    keep = lattice.inside_polygon(region, p)
    g, p = g[keep], p[keep]
    q = lattice.apply_homography(np.linalg.inv(truth), p)
    back = lattice.apply_homography(truth, np.round(q))
    err = float(np.max(np.linalg.norm(back - p, axis=1)))
    q1 = lattice.apply_homography(
        np.linalg.inv(truth), lattice.apply_homography(detected, g + [1.0, 0.0])
    )
    return err, np.mean(q1 - q, axis=0)
