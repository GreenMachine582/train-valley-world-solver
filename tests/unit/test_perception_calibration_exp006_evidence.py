"""Calibration on the 2026-12-20 build-mode session (EXP-006 in experiment-log.md).

Frames in experiments/evidence/exp-006/, all showing the build-mode grid lines by eye. A
middle-zoom pan loop (pan-mid), a zoom ladder at one spot, and a wide pan. Thresholds are the
defaults; nothing is tuned per frame. Registration is checked against itself: offsets found
along different paths must agree.
"""

from __future__ import annotations

from functools import cache
from pathlib import Path

import numpy as np
import pytest

from tvw_solver.perception import (
    BoardCalibration,
    GridDetectionConfig,
    GridModel,
    GridNotFound,
    LatticeOffset,
    RegistrationFailed,
    canonicalise,
    detect_grid,
    lattice,
    register,
)
from tvw_solver.perception.filters import load_rgb

EVIDENCE = Path(__file__).resolve().parents[2] / "experiments" / "evidence" / "exp-006"
NAMES = (
    "pan-mid-001",  # the pan loop's start
    "pan-mid-013",  # the loop's return frame
    "pan-mid-002",  # the loop's first step, about 505 px
    "pan-mid-008",  # over locked ground: padlock icons drawn over the grid
    "zoom-ladder-005",  # the closest ladder step with a detected grid
    "zoom-ladder-013",
    "zoom-ladder-020",  # the widest step
    "pan-001",  # the wide pan's first frame
)
FILES = {n: EVIDENCE / f"{n}.png" for n in NAMES}

pytestmark = pytest.mark.skipif(
    not all(p.is_file() for p in FILES.values()), reason="EXP-006 evidence not present"
)

# The acceptance before EXP-006: hull coverage gated at 0.6, no neighbour or step-ratio test.
OLD_ACCEPTANCE = GridDetectionConfig(
    min_coverage=0.6, min_neighbour_coverage=0.0, max_step_ratio=1e9
)


@cache
def _frame(name: str) -> np.ndarray:
    return load_rgb(FILES[name])


@cache
def _model(name: str) -> GridModel:
    m = detect_grid(_frame(name))
    assert isinstance(m, GridModel), (name, m.to_dict())
    return canonicalise(m)


@cache
def _register(a: str, b: str) -> LatticeOffset | RegistrationFailed:
    return register(_model(a), _frame(a), _model(b), _frame(b))


def _offset(a: str, b: str) -> tuple[int, int]:
    r = _register(a, b)
    assert isinstance(r, LatticeOffset), (a, b, r)
    return r.du, r.dv


def _pitch(m: GridModel) -> float:
    h = np.asarray(m.homography)
    q = lattice.apply_homography(np.linalg.inv(h), np.array([[720.0, 540.0]]))[0]
    p = lattice.apply_homography(h, np.array([q, q + [1.0, 0.0], q + [0.0, 1.0]]))
    return float(np.mean(np.linalg.norm(p[1:] - p[0], axis=1)))


# --- detection ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "pitch"),
    [
        ("pan-mid-001", 31.2),
        ("zoom-ladder-005", 55.1),
        ("zoom-ladder-013", 22.8),
        ("zoom-ladder-020", 15.6),
        ("pan-001", 15.6),
    ],
)
def test_grid_is_found_with_the_measured_pitch(name: str, pitch: float) -> None:
    m = _model(name)
    assert abs(_pitch(m) - pitch) < 0.5
    assert m.confidence.neighbour_coverage > 0.85
    assert m.confidence.step_ratio < 1.07


@pytest.mark.parametrize("name", ["zoom-ladder-020", "pan-001"])
def test_wide_zoom_frames_failed_the_old_hull_coverage_gate(name: str) -> None:
    """Hull coverage counts crossings hidden by buildings, clouds and locked ground: 0.49 and
    0.55 here, under the old 0.6, though the lattice is right (pitch continuous with the ladder,
    labels on the same ground as the closer steps)."""
    old = detect_grid(_frame(name), config=OLD_ACCEPTANCE)
    assert isinstance(old, GridNotFound) and old.detail.startswith("coverage ")
    assert _model(name).confidence.coverage < 0.6


def test_locked_ground_is_refused() -> None:
    """pan-mid-008 is mostly locked ground: padlock icons over faint grid lines. The fitted
    lines are lighter than the cells, not darker (contrast -2.06)."""
    r = detect_grid(_frame("pan-mid-008"))
    assert isinstance(r, GridNotFound)
    assert r.detail.startswith("line contrast -")


# --- the pan loop -------------------------------------------------------------------------


def test_pan_loop_return_frame_registers_to_the_start() -> None:
    r = _register("pan-mid-001", "pan-mid-013")
    assert isinstance(r, LatticeOffset), r
    assert (r.du, r.dv) == (3, 0)
    e = r.evidence
    assert e.supporting > 2000 and e.second_votes == 0
    assert e.residual_cells < 0.08 and e.margin_cells > 0.4


def test_long_pan_steps_are_refused_on_parallax_but_their_votes_compose() -> None:
    """pan-mid-001 -> 002 (about 505 px) and 002 -> 013 (about 607 px) are refused: the
    matches sit on buildings and move 1-2% further than the ground (residual 0.26-0.29 cells).
    Their unanimous votes still sum to the direct offset of the return frame."""
    steps = []
    for a, b in (("pan-mid-001", "pan-mid-002"), ("pan-mid-002", "pan-mid-013")):
        r = _register(a, b)
        assert isinstance(r, RegistrationFailed) and r.reason == "residual-too-high", r
        assert r.measured["second_votes"] == 0
        steps.append(tuple(r.measured["offset"]))
    assert steps == [(-6, -10), (9, 10)]
    assert (steps[0][0] + steps[1][0], steps[0][1] + steps[1][1]) == _offset(
        "pan-mid-001", "pan-mid-013"
    )


# --- the zoom ladder and across sequences -------------------------------------------------


def test_ladder_jump_of_2_4x_registers() -> None:
    r = _register("zoom-ladder-005", "zoom-ladder-013")
    assert isinstance(r, LatticeOffset), r
    assert (r.du, r.dv) == (21, 16)
    assert r.evidence.residual_cells < 0.1
    assert _pitch(_model("zoom-ladder-005")) / _pitch(_model("zoom-ladder-013")) > 2.3


def test_ladder_jump_of_3_5x_is_refused() -> None:
    r = _register("zoom-ladder-005", "zoom-ladder-020")
    assert isinstance(r, RegistrationFailed) and r.reason == "too-few-inliers", r


def test_pan_and_zoom_triangle_closes() -> None:
    """pan-mid-002 against the closest and a middle ladder step (a 1.7x zoom plus a pan, and a
    0.7x zoom plus a pan): the offsets agree with the ladder's own 5 -> 13."""
    to_close = _offset("pan-mid-002", "zoom-ladder-005")
    ladder = _offset("zoom-ladder-005", "zoom-ladder-013")
    direct = _offset("pan-mid-002", "zoom-ladder-013")
    assert (to_close[0] + ladder[0], to_close[1] + ladder[1]) == direct == (-1, 8)


def test_wide_pan_registers_to_the_widest_ladder_step() -> None:
    r = _register("zoom-ladder-020", "pan-001")
    assert isinstance(r, LatticeOffset), r
    assert (r.du, r.dv) == (1, 0)
    assert r.evidence.residual_cells < 0.15


def test_session_reaches_the_close_end_of_the_ladder_on_retry() -> None:
    """Widest step as reference, then the closest: 20 -> 5 is too wide a jump (3.5x), so step 5
    fails. Step 13 is placed from 20 and pan-mid-002 from 13; the retry places step 5 through
    pan-mid-002 (13 -> 5 directly is refused: 50 inliers, though 5 -> 13 passes with 106)."""
    names = ("zoom-ladder-020", "zoom-ladder-005", "zoom-ladder-013", "pan-mid-002")
    cal = BoardCalibration()
    for name in names:
        cal.add_frame(_frame(name), frame_id=name, path=FILES[name])
    assert list(cal.frames) == ["zoom-ladder-020", "zoom-ladder-013", "pan-mid-002"]
    placed = cal.retry_failed({"zoom-ladder-005": _frame("zoom-ladder-005")})
    assert [p.frame_id for p in placed] == ["zoom-ladder-005"] and cal.failures == []
    close, mid = cal.frames["zoom-ladder-005"], cal.frames["zoom-ladder-013"]
    assert close.registered_against == "pan-mid-002"
    # The chain agrees with the direct 5 -> 13 registration.
    assert (mid.offset[0] - close.offset[0], mid.offset[1] - close.offset[1]) == (21, 16)
    # The board point under the screen centre is the same at both zooms (the ladder did not
    # pan): EXP-006 found (47.6, 34.9) at steps 5, 13 and 20 in the session calibration.
    np.testing.assert_allclose(
        close.screen_to_board(720, 540), mid.screen_to_board(720, 540), atol=0.25
    )


def test_screen_sized_badges_make_the_lattices_disagree() -> None:
    """pan-mid-001 against ladder step 13: the matches sit on the town's nameplate and badges,
    which shrink less than the ground when zooming out, so the lattice map is not a
    translation."""
    r = _register("pan-mid-001", "zoom-ladder-013")
    assert isinstance(r, RegistrationFailed) and r.reason == "axes-disagree", r
