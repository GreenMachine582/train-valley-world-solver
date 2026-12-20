"""Board calibration on saved game frames (EXP-004 in experiments/experiment-log.md).

Frames: pair 16's grid-on frame and pair 1's grid-off frame (experiments/evidence/exp-002/),
and pair 17's two frames plus the unpaired grid-off-018 (experiments/evidence/exp-004/). By
EXP-003/EXP-004: 16-on and 17-off show one camera position, 17-on and 18-off another, at a
wider zoom and panned; pair 1 shows a different part of the map at a third zoom. All five show
the grid lines. Thresholds are the defaults; nothing is tuned per frame.
"""

from __future__ import annotations

from functools import cache
from pathlib import Path

import numpy as np
import pytest

from tvw_solver.perception import (
    BoardCalibration,
    FrameCalibration,
    GridModel,
    LatticeOffset,
    RegistrationFailed,
    canonicalise,
    detect_grid,
    is_canonical,
    register,
)
from tvw_solver.perception.calibration import axis_angles
from tvw_solver.perception.filters import load_rgb

EVIDENCE = Path(__file__).resolve().parents[2] / "experiments" / "evidence"
FILES = {
    "16-on": EVIDENCE / "exp-002" / "pair-016-grid-on.png",
    "1-off": EVIDENCE / "exp-002" / "pair-001-grid-off.png",
    "17-off": EVIDENCE / "exp-004" / "pair-017-grid-off.png",
    "17-on": EVIDENCE / "exp-004" / "pair-017-grid-on.png",
    "18-off": EVIDENCE / "exp-004" / "unpaired-018-grid-off.png",
}

pytestmark = pytest.mark.skipif(
    not all(p.is_file() for p in FILES.values()), reason="EXP-002/EXP-004 evidence not present"
)


@cache
def _frame(name: str) -> np.ndarray:
    return load_rgb(FILES[name])


@cache
def _model(name: str) -> GridModel:
    m = detect_grid(_frame(name))
    assert isinstance(m, GridModel), m.to_dict()
    return m


@cache
def _register(a: str, b: str) -> LatticeOffset | RegistrationFailed:
    return register(canonicalise(_model(a)), _frame(a), canonicalise(_model(b)), _frame(b))


@pytest.mark.parametrize("name", sorted(FILES))
def test_detected_axes_are_canonical_from_screen_geometry(name: str) -> None:
    m = _model(name)
    assert is_canonical(m) and canonicalise(m) is m
    u, v = axis_angles(np.asarray(m.homography), tuple(np.asarray(m.region).mean(axis=0)))
    assert 35.0 < u < 45.0 and -45.0 < v < -35.0  # EXP-004: +38.6..+39.8, -38.2..-39.4


@pytest.mark.parametrize(("a", "b"), [("16-on", "17-off"), ("17-on", "18-off")])
def test_same_camera_frames_register_with_identity_motion(a: str, b: str) -> None:
    r = _register(a, b)
    assert isinstance(r, LatticeOffset), r.to_dict()
    assert r.evidence.residual_px < 0.5 and r.evidence.second_votes == 0
    np.testing.assert_allclose(np.asarray(r.evidence.screen_homography), np.eye(3), atol=0.02)


def test_cross_zoom_offsets_are_consistent() -> None:
    """16-on/17-off (one view) against 17-on/18-off (wider, panned): four registrations, one
    answer, and it composes with the same-view offsets."""
    pairs = [("16-on", "17-on"), ("17-off", "17-on"), ("17-off", "18-off"), ("16-on", "18-off")]
    results = {p: _register(*p) for p in pairs}
    for p, r in results.items():
        assert isinstance(r, LatticeOffset), (p, r.to_dict())
        e = r.evidence
        assert e.supporting >= 100 and e.second_votes * 5 <= e.votes, (p, e)
        assert e.margin_cells > 0.3, (p, e)
    same_a, same_b = _register("16-on", "17-off"), _register("17-on", "18-off")
    assert isinstance(same_a, LatticeOffset) and isinstance(same_b, LatticeOffset)
    a = results[("16-on", "17-on")]
    b = results[("17-off", "17-on")]
    c = results[("17-off", "18-off")]
    assert isinstance(a, LatticeOffset) and isinstance(b, LatticeOffset)
    assert isinstance(c, LatticeOffset)
    assert (a.du, a.dv) == (same_a.du + b.du, same_a.dv + b.dv)
    assert (c.du, c.dv) == (b.du + same_b.du, b.dv + same_b.dv)


def test_frames_from_another_part_of_the_map_are_refused() -> None:
    r = _register("1-off", "17-on")
    assert isinstance(r, RegistrationFailed), r.to_dict()


@cache
def _session() -> BoardCalibration:
    cal = BoardCalibration()
    for name in ("16-on", "17-off", "17-on", "18-off", "1-off"):
        cal.add_frame(_frame(name), frame_id=name, path=FILES[name])
    return cal


def test_session_places_the_overlapping_frames_and_refuses_the_rest() -> None:
    cal = _session()
    assert cal.reference_id == "16-on"
    assert sorted(cal.frames) == ["16-on", "17-off", "17-on", "18-off"]
    assert [f.frame_id for f in cal.failures] == ["1-off"]
    assert cal.failures[0].reason == "registration-failed"


@pytest.mark.parametrize(("a", "b"), [("16-on", "17-off"), ("17-on", "18-off")])
def test_same_view_frames_get_the_same_board_to_screen(a: str, b: str) -> None:
    fa, fb = _session().frames[a], _session().frames[b]
    u0, u1, v0, v1 = fa.region_board
    probe = np.array([[u, v] for u in range(u0, u1, 4) for v in range(v0, v1, 4)], dtype=float)
    pa = np.array([fa.board_to_screen(u, v) for u, v in probe])
    pb = np.array([fb.board_to_screen(u, v) for u, v in probe])
    assert np.percentile(np.linalg.norm(pa - pb, axis=1), 95) < 1.0


def test_a_ground_landmark_falls_in_the_same_board_cell_at_both_zooms() -> None:
    """Hand-read pixel positions (EXP-004): the centre of the blue occupied cell just below the
    green signal on the paper mill's track, in each zoom."""
    cal = _session()
    landmark: dict[str, tuple[float, float]] = {
        "17-off": (1335.0, 927.0),
        "17-on": (955.0, 927.0),
        "18-off": (955.0, 927.0),
    }
    cells = set()
    for name, (x, y) in landmark.items():
        fc = cal.frames[name]
        assert isinstance(fc, FrameCalibration)
        u, v = fc.screen_to_board(x, y)
        # Read by eye at the cell centre, so the point should sit well inside the cell.
        assert 0.25 < u % 1 < 0.75 and 0.25 < v % 1 < 0.75, (name, u, v)
        cells.add(fc.board_cell_at(x, y))
    assert len(cells) == 1, cells
