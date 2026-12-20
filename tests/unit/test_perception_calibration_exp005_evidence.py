"""Calibration end to end on the 2026-12-20 pan/zoom session (EXP-005 in experiment-log.md).

Frames in experiments/evidence/exp-005/. Only build-mode-002 shows the build-mode grid lines
(by eye and by detect_grid); the pan, zoom-ladder and pan-over frames were captured outside a
build mode. So board calibration places build-mode-002 alone and refuses the rest with
grid-not-found, and the overlap between frames is measured with `screen_motion`, the first stage
of registration. Thresholds are the defaults; nothing is tuned per frame.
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
    GridNotFound,
    RegistrationFailed,
    ScreenMotion,
    canonicalise,
    detect_grid,
    lattice,
    screen_motion,
)
from tvw_solver.perception.filters import load_rgb, to_gray

EVIDENCE = Path(__file__).resolve().parents[2] / "experiments" / "evidence" / "exp-005"
NAMES = (
    "build-mode-002",  # the reference: the only frame with grid lines
    "build-mode-001",
    "zoom-ladder-001",
    "zoom-ladder-009",
    "zoom-ladder-020",
    "pan-001",
    "pan-002",
    "pan-over-005",
)
FILES = {n: EVIDENCE / f"{n}.png" for n in NAMES}

pytestmark = pytest.mark.skipif(
    not all(p.is_file() for p in FILES.values()), reason="EXP-005 evidence not present"
)


@cache
def _frame(name: str) -> np.ndarray:
    return load_rgb(FILES[name])


@cache
def _gray(name: str) -> np.ndarray:
    return to_gray(_frame(name))


@cache
def _motion(a: str, b: str) -> ScreenMotion | RegistrationFailed:
    return screen_motion(_gray(a), _gray(b))


def _found(a: str, b: str) -> ScreenMotion:
    m = _motion(a, b)
    assert isinstance(m, ScreenMotion), (a, b, m)
    return m


def _scale_and_shift(m: ScreenMotion) -> tuple[float, tuple[float, float]]:
    """Least-squares similarity on the inliers (closed form, deterministic): its scale, and
    where it moves the frame centre."""
    za = m.points_a[:, 0] + 1j * m.points_a[:, 1]
    zb = m.points_b[:, 0] + 1j * m.points_b[:, 1]
    ca, cb = za - za.mean(), zb - zb.mean()
    a = np.sum(np.conj(ca) * cb) / np.sum(np.abs(ca) ** 2)
    centre = 720.0 + 540.0j
    move = a * (centre - za.mean()) + zb.mean() - centre
    return float(abs(a)), (float(move.real), float(move.imag))


# --- grid lines ---------------------------------------------------------------------------


def test_build_mode_at_the_widest_view_shows_a_grid() -> None:
    m = detect_grid(_frame("build-mode-002"))
    assert isinstance(m, GridModel), m.to_dict()
    assert canonicalise(m) is m
    # EXP-005: 2748 points, hull coverage 0.601 (then gated at 0.6), RMS 1.105 px (limit 1.2).
    # EXP-006 gates neighbour coverage instead (0.89 on this frame); the RMS margin stays thin.
    assert m.confidence.points > 2000
    h = np.asarray(m.homography)
    q = lattice.apply_homography(np.linalg.inv(h), np.array([[720.0, 540.0]]))[0]
    p = lattice.apply_homography(h, np.array([q, q + [1.0, 0.0], q + [0.0, 1.0]]))
    steps = np.linalg.norm(p[1:] - p[0], axis=1)
    assert np.all((steps > 14.5) & (steps < 17.0)), steps  # about 15.7 px at the frame centre


@pytest.mark.parametrize("name", NAMES[1:])
def test_frames_without_grid_lines_stay_refused(name: str) -> None:
    r = detect_grid(_frame(name))
    assert isinstance(r, GridNotFound), r.to_dict()
    assert int(r.measured.get("points") or 0) < 100  # EXP-005: at most 32 on any of the 32 frames


def test_session_places_only_the_grid_frame() -> None:
    # One frame of each sequence (the other seven are refused one by one above).
    names = ("build-mode-002", "build-mode-001", "zoom-ladder-020", "pan-001")
    cal = BoardCalibration()
    for name in names:
        cal.add_frame(_frame(name), frame_id=name, path=FILES[name])
    assert cal.reference_id == "build-mode-002"
    assert list(cal.frames) == ["build-mode-002"]
    assert isinstance(cal.frames["build-mode-002"], FrameCalibration)
    assert [f.frame_id for f in cal.failures] == list(names[1:])
    assert {f.reason for f in cal.failures} == {"grid-not-found"}


# --- screen motion ------------------------------------------------------------------------


def test_build_mode_frames_share_one_camera_position() -> None:
    m = _found("build-mode-001", "build-mode-002")
    assert m.inliers > 2000
    corners = np.array([[100.0, 80.0], [1340.0, 80.0], [1340.0, 1000.0], [100.0, 1000.0]])
    moved = lattice.apply_homography(m.homography, corners)
    assert np.max(np.linalg.norm(moved - corners, axis=1)) < 0.2


def test_zoom_ladder_registers_where_exp005_says() -> None:
    # Adjacent to build mode at the widest view, about the same zoom.
    scale, _ = _scale_and_shift(_found("build-mode-002", "zoom-ladder-020"))
    assert 0.97 < scale < 1.03
    # Step 9 to step 20 directly: a zoom out by about 2x, the widest direct jump from step 9
    # that passes the gates (93 inliers against min_inliers 80 in EXP-005).
    scale, (dx, dy) = _scale_and_shift(_found("zoom-ladder-009", "zoom-ladder-020"))
    assert 0.44 < scale < 0.55 and abs(dx) < 10 and abs(dy) < 10


@pytest.mark.parametrize("other", ["zoom-ladder-009", "zoom-ladder-020"])
def test_closest_zoom_step_stays_refused(other: str) -> None:
    """Step 1 (closest zoom, plain ground) matched nothing in EXP-005."""
    r = _motion("zoom-ladder-001", other)
    assert isinstance(r, RegistrationFailed), r
    assert r.reason == "too-few-matches"


def test_quarter_screen_pan_registers() -> None:
    m = _found("pan-001", "pan-002")
    scale, (dx, dy) = _scale_and_shift(m)
    assert m.inliers > 300  # EXP-005: 477
    assert 0.94 < scale < 1.0
    assert -430 < dx < -395 and -45 < dy < -5  # EXP-005: about (-412, -25)


def test_cross_zoom_triangle_closes() -> None:
    """build-mode-002 -> zoom-ladder-020 -> pan-over-005 against the direct pair (EXP-005:
    median 0.66 px, 95th percentile 1.89 px over the 519 direct inliers)."""
    ab = _found("build-mode-002", "zoom-ladder-020")
    bc = _found("zoom-ladder-020", "pan-over-005")
    ac = _found("build-mode-002", "pan-over-005")
    chained = lattice.apply_homography(bc.homography @ ab.homography, ac.points_a)
    direct = lattice.apply_homography(ac.homography, ac.points_a)
    d = np.linalg.norm(chained - direct, axis=1)
    assert np.median(d) < 1.5 and np.percentile(d, 95) < 3.0, (np.median(d), np.percentile(d, 95))


def test_pan_frame_registers_to_the_wide_view_but_not_to_build_mode() -> None:
    """pan-001 against the widest views: two pass, one is refused (EXP-005: 158, 204 and 60
    inliers). Both that pass put pan-001 at about 1.55x the widest zoom (1.553 and 1/0.635)."""
    scale, _ = _scale_and_shift(_found("zoom-ladder-020", "pan-001"))
    assert 1.45 < scale < 1.65
    scale, _ = _scale_and_shift(_found("pan-001", "pan-over-005"))
    assert 0.59 < scale < 0.69
    r = _motion("build-mode-002", "pan-001")
    assert isinstance(r, RegistrationFailed) and r.reason == "too-few-inliers", r
