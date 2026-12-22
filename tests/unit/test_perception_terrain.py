"""Terrain offsets (perception/terrain.py) on synthetic pinhole cameras and crossings.

The cameras echo EXP-008's measurements (focal length about 4100 px, elevation 54.7 degrees,
grid at 45 degrees to the screen), but nothing here depends on those values being the game's.
"""

from __future__ import annotations

import numpy as np
import pytest
from numpy.typing import NDArray

from tvw_solver.perception import GridDetectionConfig, grid, terrain

CX, CY = 720.0, 540.0


def camera(
    focal: float = 4100.0, elevation: float = 54.7, yaw: float = 45.0, distance: float = 120.0
) -> NDArray[np.float64]:
    """3 x 4 projection of world (u, v, z, 1), z up, looking at board (10, 10)."""
    e, a = np.radians(elevation), np.radians(yaw)
    forward = np.array([np.cos(e) * np.cos(a), np.cos(e) * np.sin(a), -np.sin(e)])
    right = np.array([np.sin(a), -np.cos(a), 0.0])
    down = np.cross(forward, right)
    r = np.stack([right, down, forward])
    centre = np.array([10.0, 10.0, 0.0]) - distance * forward
    k = np.array([[focal, 0.0, CX], [0.0, focal, CY], [0.0, 0.0, 1.0]])
    p = k @ np.column_stack([r, -r @ centre])
    return np.asarray(p / p[2, 3], dtype=np.float64)


def homography(p: NDArray[np.float64]) -> NDArray[np.float64]:
    return np.asarray(p[:, [0, 1, 3]], dtype=np.float64)


def project(p: NDArray[np.float64], uvz: NDArray[np.float64]) -> NDArray[np.float64]:
    q = np.column_stack([uvz, np.ones(len(uvz))]) @ p.T
    return np.asarray(q[:, :2] / q[:, 2:], dtype=np.float64)


def test_fit_camera_recovers_focal_length_and_elevation() -> None:
    p = camera()
    cam = terrain.fit_camera(homography(p), (CX, CY))
    assert cam is not None
    assert cam.focal_px == pytest.approx(4100.0, rel=1e-6)
    assert cam.elevation_deg == pytest.approx(54.7, abs=1e-6)
    assert cam.axis_ratio == pytest.approx(1.0, abs=1e-9)
    assert cam.distance_cells == pytest.approx(120.0, rel=1e-6)


def test_fit_camera_projects_heights_like_the_true_camera() -> None:
    p = camera()
    cam = terrain.fit_camera(homography(p), (CX, CY))
    assert cam is not None
    uvz = np.array([[10.0, 10.0, 0.5], [3.0, 17.0, -1.0], [20.0, 2.0, 2.0]])
    np.testing.assert_allclose(cam.project_many(uvz), project(p, uvz), atol=1e-6)
    x, y = cam.project(3.0, 17.0, -1.0)
    z, rest = cam.height_for(3.0, 17.0, x, y)
    assert z == pytest.approx(-1.0, abs=1e-6)
    assert rest == pytest.approx(0.0, abs=1e-6)


def test_height_direction_points_up_the_screen() -> None:
    cam = terrain.fit_camera(homography(camera()), (CX, CY))
    assert cam is not None
    dx, dy = cam.height_direction(10.0, 10.0)
    assert dy < -0.99  # a rise moves the vertex up the screen at the centre


def test_fit_camera_refuses_an_affine_map() -> None:
    affine = np.array([[20.0, 20.0, 300.0], [15.0, -15.0, 200.0], [0.0, 0.0, 1.0]])
    assert terrain.fit_camera(affine, (CX, CY)) is None


def crossings(
    p: NDArray[np.float64], rng: np.random.Generator, noise: float = 0.2
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """Crossings of a flat area (u 0-14) and of a terrace at z = 0.5 (u 17-30), v 0-25."""
    rows = []
    for u in range(0, 31):
        if u in (15, 16):
            continue  # the cliff: no grid lines drawn
        for v in range(0, 26):
            rows.append((u, v, 0.5 if u >= 17 else 0.0))
    uvz = np.array(rows, dtype=np.float64)
    pts = project(p, uvz) + rng.normal(0.0, noise, (len(uvz), 2))
    return pts, np.ones(len(pts))


def test_patches_separate_a_terrace_and_fit_its_height() -> None:
    p = camera()
    pts, w = crossings(p, np.random.default_rng(0))
    h = homography(p)
    cam = terrain.fit_camera(h, (CX, CY))
    assert cam is not None
    patches = terrain.plane_patches(pts, w, h)
    assert [len(q.points) for q in patches] == [15 * 26, 14 * 26]
    fits = {len(q.points): terrain.fit_patch_height(q, cam) for q in patches}
    flat_fit, terrace_fit = fits[15 * 26], fits[14 * 26]
    assert flat_fit is not None and terrace_fit is not None
    assert flat_fit.z == pytest.approx(0.0, abs=0.01)
    assert terrace_fit.z == pytest.approx(0.5, abs=0.01)
    assert terrace_fit.rms_px < 0.4
    assert terrace_fit.alias_rms_px > 3 * terrace_fit.rms_px


def test_vertex_heights_name_each_crossings_vertex() -> None:
    p = camera()
    pts, w = crossings(p, np.random.default_rng(1), noise=0.0)
    h = homography(p)
    cam = terrain.fit_camera(h, (CX, CY))
    assert cam is not None
    terrace = next(q for q in terrain.plane_patches(pts, w, h) if len(q.points) == 14 * 26)
    fit = terrain.fit_patch_height(terrace, cam)
    assert fit is not None
    verts, zs, rest = terrain.vertex_heights(terrace, cam, fit.shift)
    assert verts[:, 0].min() == 17 and verts[:, 0].max() == 30
    np.testing.assert_allclose(zs, 0.5, atol=1e-6)
    np.testing.assert_allclose(rest, 0.0, atol=1e-6)


def test_small_groups_are_not_patches() -> None:
    p = camera()
    pts, w = crossings(p, np.random.default_rng(2))
    h = homography(p)
    stray = project(p, np.array([[40.3, 40.6, 0.0], [41.3, 40.6, 0.0]]))
    patches = terrain.plane_patches(np.vstack([pts, stray]), np.ones(len(pts) + 2), h)
    assert len(patches) == 2


def test_crossing_points_are_subpixel_maxima_above_the_threshold() -> None:
    yy, xx = np.mgrid[0:60, 0:80].astype(np.float32)
    score = np.zeros((60, 80), np.float32)
    for x, y, a in ((20.3, 15.6, 10.0), (55.7, 40.2, 8.0), (60.0, 10.0, 0.5)):
        score += a * np.exp(-((xx - x) ** 2 + (yy - y) ** 2) / 4.0)
    pts, s = terrain.crossing_points(score, level=10.0, min_score=0.15)
    order = np.argsort(pts[:, 0])
    np.testing.assert_allclose(pts[order], [[20.3, 15.6], [55.7, 40.2]], atol=0.1)
    assert len(s) == 2


def test_crossing_score_finds_no_families_on_a_blank_frame() -> None:
    blank = np.full((120, 160), 100.0, np.float32)
    cfg = GridDetectionConfig(margin_top=8, margin_bottom=8, margin_left=8, margin_right=8)
    assert grid.crossing_score(blank, grid.search_mask(blank.shape, cfg), cfg) is None
