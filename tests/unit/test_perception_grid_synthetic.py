"""Grid detection on synthetic frames with known homographies (tests/unit/grid_synth.py)."""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import pytest
from grid_synth import (
    Scene,
    background,
    blobs,
    grid_frame,
    plain_frame,
    reprojection_error,
    synth_config,
    to_rgb,
    true_homography,
)

from tvw_solver.perception import GridModel, GridNotFound, cell_at, cell_polygon, detect_grid
from tvw_solver.perception.grid import _acceptance, neighbour_coverage

H = true_homography()
CFG = synth_config()


def _assert_recovers(result: GridModel | GridNotFound, h_true: np.ndarray = H) -> GridModel:
    assert isinstance(result, GridModel), result
    err, step = reprojection_error(np.asarray(result.homography), np.asarray(result.region), h_true)
    assert err < 1.0
    # Canonical axes: the detected u axis is the true u axis (down-right), one cell per step.
    np.testing.assert_allclose(step, [1.0, 0.0], atol=0.02)
    assert result.confidence.rms_px < 1.0
    return result


@pytest.mark.parametrize("seed", [0, 1])
def test_single_frame_recovers_the_lattice(seed: int) -> None:
    r = _assert_recovers(detect_grid(grid_frame(Scene(seed=seed)), config=CFG))
    assert r.method == "single-frame"
    assert r.region_uv[0] == 0 and r.region_uv[2] == 0
    assert r.confidence.points >= CFG.min_points


def test_single_frame_with_stronger_perspective() -> None:
    h = true_homography(step=22.0, angle_deg=38.0, persp=3.0e-3)
    _assert_recovers(detect_grid(grid_frame(Scene(seed=4), h), config=CFG), h)


def test_thirty_percent_occlusion() -> None:
    r = _assert_recovers(detect_grid(grid_frame(Scene(seed=2), occlude=0.3), config=CFG))
    xs = np.asarray(r.region)[:, 0]
    assert xs.max() < 480 * 0.7 + 2  # the region stops at the occluder


def test_pair_difference_without_shift() -> None:
    scene = Scene(seed=5)
    r = _assert_recovers(detect_grid(grid_frame(scene), reference=plain_frame(scene), config=CFG))
    assert r.method == "pair-diff"
    assert r.grid_frame == "image"
    assert r.alignment is not None and not r.alignment.corrected


def test_pair_difference_reports_when_the_reference_has_the_grid() -> None:
    scene = Scene(seed=5)
    r = _assert_recovers(detect_grid(plain_frame(scene), reference=grid_frame(scene), config=CFG))
    assert r.grid_frame == "reference"


def test_pair_difference_aligns_a_small_shift() -> None:
    scene = Scene(seed=1)
    r = _assert_recovers(
        detect_grid(grid_frame(scene), reference=plain_frame(scene, 1.3, -0.8), config=CFG)
    )
    assert r.alignment is not None and r.alignment.corrected
    assert (r.alignment.dx, r.alignment.dy) == pytest.approx((-1.3, 0.8), abs=0.15)


def test_pair_difference_refuses_a_moved_camera() -> None:
    scene = Scene(seed=1)
    r = detect_grid(grid_frame(scene), reference=plain_frame(scene, 12.0, 5.0), config=CFG)
    assert isinstance(r, GridNotFound)
    assert r.reason == "camera-moved"
    assert r.measured["dx"] == pytest.approx(-12.0, abs=0.3)


def test_pair_difference_refuses_different_sizes() -> None:
    scene = Scene(seed=1)
    r = detect_grid(grid_frame(scene), reference=plain_frame(scene)[:-10], config=CFG)
    assert isinstance(r, GridNotFound) and r.reason == "size-mismatch"


@pytest.mark.parametrize("seed", [0, 3])
def test_no_grid_gives_not_found(seed: int) -> None:
    scene = Scene(seed=seed)
    frame = to_rgb(background(scene) - blobs(scene))
    r = detect_grid(frame, config=CFG)
    assert isinstance(r, GridNotFound)
    assert r.provenance.inputs[0].role == "image"


def test_cells_of_a_detected_model_line_up_with_the_true_lattice() -> None:
    r = _assert_recovers(detect_grid(grid_frame(Scene(seed=0)), config=CFG))
    u = (r.region_uv[0] + r.region_uv[1]) // 2
    v = (r.region_uv[2] + r.region_uv[3]) // 2
    poly = np.array(cell_polygon(r, u, v))
    centre = poly.mean(axis=0)
    assert cell_at(r, float(centre[0]), float(centre[1])) == (u, v)
    from tvw_solver.perception import lattice

    q = lattice.apply_homography(np.linalg.inv(H), poly)
    np.testing.assert_allclose(q, np.round(q), atol=0.05)  # corners sit on true intersections


def test_detection_is_deterministic() -> None:
    frame = grid_frame(Scene(seed=0))
    a = detect_grid(frame, config=CFG)
    b = detect_grid(frame, config=CFG)
    assert a.to_dict() == b.to_dict()


# --- acceptance: neighbour coverage and step ratio (EXP-006) -------------------------------


def _box(u1: int, v1: int) -> np.ndarray:
    gu, gv = np.meshgrid(np.arange(u1 + 1), np.arange(v1 + 1))
    return np.stack([gu.ravel(), gv.ravel()], axis=1)


def test_neighbour_coverage_of_a_full_lattice_is_one() -> None:
    uv = _box(20, 15)
    assert neighbour_coverage(uv, np.ones(len(uv), dtype=bool), 4) == 1.0


def test_neighbour_coverage_ignores_an_occluded_patch() -> None:
    box = _box(30, 30)
    hole = (box[:, 0] >= 8) & (box[:, 0] <= 22) & (box[:, 1] >= 8) & (box[:, 1] <= 22)
    uv = box[~hole]
    hull_coverage = len(uv) / len(box)  # the patch is inside the region: hull coverage drops
    assert hull_coverage < 0.8
    assert neighbour_coverage(uv, np.ones(len(box), dtype=bool), 4) > 0.95


@pytest.mark.parametrize("scale", [(2, 1), (1, 2), (2, 2)])
def test_neighbour_coverage_of_a_half_step_lattice_is_zero(scale: tuple[int, int]) -> None:
    uv = _box(20, 15) * np.array(scale)  # true crossings indexed at half the step
    n = (20 * scale[0] + 1) * (15 * scale[1] + 1)
    assert neighbour_coverage(uv, np.ones(n, dtype=bool), 4) == 0.0


def test_detected_lattice_reports_neighbour_coverage_and_a_square_step() -> None:
    r = _assert_recovers(detect_grid(grid_frame(Scene(seed=2), occlude=0.3), config=CFG))
    assert r.confidence.neighbour_coverage > 0.9
    assert 1.0 <= r.confidence.step_ratio < 1.1


def test_a_basis_that_mixes_the_families_is_refused() -> None:
    r = detect_grid(grid_frame(Scene(seed=0)), config=CFG)
    assert isinstance(r, GridModel)
    sheared = replace(r.confidence, step_ratio=1.54)  # (u + v, v): EXP-006, pan-004
    assert _acceptance(sheared, CFG) == (
        "step ratio 1.54 > 1.25: the basis mixes the line families"
    )
    assert _acceptance(r.confidence, CFG) is None
