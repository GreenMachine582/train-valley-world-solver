"""Grid detection on synthetic frames with known homographies (tests/unit/grid_synth.py)."""

from __future__ import annotations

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
