from __future__ import annotations

import numpy as np
import pytest

from tvw_solver.perception import (
    GridConfidence,
    GridDetectionConfig,
    GridModel,
    Provenance,
    cell_at,
    cell_polygon,
    grid_coordinates,
    lattice,
)

H_TRUE = np.array([[18.0, 18.0, 300.0], [15.0, -15.0, 240.0], [-2e-3, 2e-3, 1.0]])


def _grid(n: int = 6) -> np.ndarray:
    u, v = np.meshgrid(np.arange(-n, n + 1), np.arange(-n, n + 1))
    return np.stack([u.ravel(), v.ravel()], axis=1).astype(np.float64)


def test_fit_homography_recovers_a_projective_map_exactly() -> None:
    src = _grid()
    h = lattice.fit_homography(src, lattice.apply_homography(H_TRUE, src))
    assert h is not None
    np.testing.assert_allclose(h, H_TRUE / H_TRUE[2, 2], rtol=1e-8, atol=1e-10)


def test_fit_homography_from_four_points() -> None:
    src = np.array([[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]])
    h = lattice.fit_homography(src, lattice.apply_homography(H_TRUE, src))
    assert h is not None
    np.testing.assert_allclose(
        lattice.apply_homography(h, _grid()), lattice.apply_homography(H_TRUE, _grid()), atol=1e-6
    )


def test_fit_homography_refuses_collinear_points() -> None:
    src = np.array([[0.0, 0.0], [1.0, 0.0], [2.0, 0.0], [3.0, 0.0]])
    assert lattice.fit_homography(src, src) is None


def test_ransac_ignores_outliers_with_a_fixed_seed() -> None:
    rng = np.random.default_rng(3)
    src = _grid()
    dst = lattice.apply_homography(H_TRUE, src) + rng.normal(0, 0.2, (len(src), 2))
    bad = rng.choice(len(src), 30, replace=False)
    dst[bad] += rng.uniform(15, 40, (30, 2))
    out = lattice.ransac_homography(src, dst, threshold=2.0, iterations=300, seed=0)
    assert out is not None
    h, inliers = out
    assert not inliers[bad].any()
    assert inliers.sum() == len(src) - 30
    err = np.linalg.norm(
        lattice.apply_homography(h, src) - lattice.apply_homography(H_TRUE, src), axis=1
    )
    assert err.max() < 0.5
    again = lattice.ransac_homography(src, dst, threshold=2.0, iterations=300, seed=0)
    assert again is not None
    np.testing.assert_array_equal(again[0], h)


def test_orientation_families_finds_two_peaks() -> None:
    rng = np.random.default_rng(0)
    angles = np.concatenate(
        [rng.normal(40, 2, 500), rng.normal(140, 2, 400), rng.uniform(0, 180, 300)]
    )
    fam = lattice.orientation_families(angles, np.ones_like(angles), min_separation=30)
    assert fam is not None
    t1, t2, s1, s2 = fam
    assert t1 == pytest.approx(40, abs=1.0)
    assert t2 == pytest.approx(140, abs=1.0)
    assert s1 > s2 > 10 / 180


def test_orientation_families_wraps_around_zero() -> None:
    angles = np.array([178.0, 179.0, 1.0, 2.0] * 50 + [90.0] * 100)
    fam = lattice.orientation_families(angles, np.ones_like(angles), min_separation=30)
    assert fam is not None
    d = min(fam[0] % 180, 180 - fam[0] % 180)
    assert d < 2.0
    assert fam[1] == pytest.approx(90.5, abs=1.0)


def test_canonical_axes_orders_down_right_first_and_points_right() -> None:
    assert lattice.canonical_axes(140.0, 40.0) == (40.0, -40.0)
    assert lattice.canonical_axes(220.0, 320.0) == (40.0, -40.0)


def test_spacing_along_finds_the_step_not_a_multiple() -> None:
    t = np.arange(0, 12) * 20.0
    rows = [
        np.stack([t * np.cos(0.7), t * np.sin(0.7)], axis=1) + k * np.array([25.0, -25.0])
        for k in range(5)
    ]
    pts = np.concatenate(rows)
    s = lattice.spacing_along(pts, np.degrees(0.7), 4.0, 8.0, 60.0)
    assert s == pytest.approx(20.0, abs=0.6)


def test_point_index_nearest_within_radius() -> None:
    pts = np.array([[0.0, 0.0], [10.0, 0.0], [10.5, 0.2]])
    idx = lattice.PointIndex(pts, bucket=4.0)
    assert idx.nearest(10.4, 0.0, 1.0) == 2
    assert idx.nearest(5.0, 0.0, 1.0) is None


def test_grow_lattice_follows_perspective() -> None:
    g = _grid(8)
    pts = lattice.apply_homography(H_TRUE, g)
    index = lattice.PointIndex(pts, bucket=8.0)
    centre = int(np.argmin(np.linalg.norm(g, axis=1)))
    a = lattice.apply_homography(H_TRUE, np.array([[1.0, 0.0]]))[0] - pts[centre]
    b = lattice.apply_homography(H_TRUE, np.array([[0.0, 1.0]]))[0] - pts[centre]
    assigned = lattice.grow_lattice(index, lattice.Seed(centre, a, b), tolerance=0.25)
    assert len(assigned) == len(g)
    for i, (u, v) in assigned.items():
        assert (u, v) == (int(g[i, 0]), int(g[i, 1]))


def test_convex_hull_and_inside() -> None:
    pts = np.array([[0.0, 0.0], [4.0, 0.0], [4.0, 3.0], [0.0, 3.0], [2.0, 1.0]])
    hull = lattice.convex_hull(pts)
    assert len(hull) == 4
    inside = lattice.inside_polygon(hull, np.array([[2.0, 1.5], [5.0, 1.0], [-0.1, 2.0]]))
    assert inside.tolist() == [True, False, False]


def _model(h: np.ndarray) -> GridModel:
    conf = GridConfidence(100, 100, 1.0, 0.1, 10, 10, 2.0, 1.0, 0.0)
    prov = Provenance(inputs=(), config=GridDetectionConfig(), solver_version="test")
    return GridModel(
        homography=tuple(tuple(float(c) for c in r) for r in h),
        region=((0.0, 0.0), (1.0, 0.0), (1.0, 1.0)),
        region_uv=(0, 10, 0, 10),
        confidence=conf,
        method="single-frame",
        grid_frame="image",
        alignment=None,
        provenance=prov,
    )


@pytest.mark.parametrize(("u", "v"), [(0, 0), (3, 7), (-2, 5), (9, -4)])
def test_cell_polygon_and_cell_at_round_trip(u: int, v: int) -> None:
    m = _model(H_TRUE)
    poly = np.array(cell_polygon(m, u, v))
    np.testing.assert_allclose(poly[0], lattice.apply_homography(H_TRUE, np.array([[u, v]]))[0])
    np.testing.assert_allclose(
        poly[2], lattice.apply_homography(H_TRUE, np.array([[u + 1, v + 1]]))[0]
    )
    centre = lattice.apply_homography(H_TRUE, np.array([[u + 0.5, v + 0.5]]))[0]
    assert cell_at(m, float(centre[0]), float(centre[1])) == (u, v)
    gu, gv = grid_coordinates(m, float(centre[0]), float(centre[1]))
    assert (gu, gv) == pytest.approx((u + 0.5, v + 0.5), abs=1e-9)
    # Points just inside each corner stay in the cell.
    for cu, cv in ((u + 0.02, v + 0.02), (u + 0.98, v + 0.98)):
        p = lattice.apply_homography(H_TRUE, np.array([[cu, cv]]))[0]
        assert cell_at(m, float(p[0]), float(p[1])) == (u, v)


def test_config_round_trips_and_refuses_unknown_keys() -> None:
    cfg = GridDetectionConfig(min_points=50)
    assert GridDetectionConfig.from_dict(cfg.to_dict()) == cfg
    with pytest.raises(ValueError, match="min_pionts"):
        GridDetectionConfig.from_dict({"min_pionts": 3})
