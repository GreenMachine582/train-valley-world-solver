"""`screen_motion`, registration's first stage, on synthetic boards with a known camera move."""

from __future__ import annotations

from functools import cache

import numpy as np
from board_synth import base_view, board_frame, calib_config, panned, scenery, zoomed

from tvw_solver.perception import RegistrationFailed, ScreenMotion, lattice, screen_motion
from tvw_solver.perception.filters import to_gray

VIEWS: dict[str, np.ndarray] = {
    "base": base_view(),
    "pan": panned(base_view(), 3.6, -2.3),
    "zoom-out": zoomed(base_view(), 0.8),
    "far": panned(base_view(), 40.0, 0.0),  # no ground in common with base
}


@cache
def _gray(view: str) -> np.ndarray:
    return to_gray(board_frame(scenery(0), VIEWS[view], noise_seed=sorted(VIEWS).index(view)))


def _true_motion(a: str, b: str) -> np.ndarray:
    return np.asarray(VIEWS[b] @ np.linalg.inv(VIEWS[a]), dtype=np.float64)


def test_screen_motion_recovers_a_pan_and_a_zoom() -> None:
    for b in ("pan", "zoom-out"):
        m = screen_motion(_gray("base"), _gray(b), calib_config())
        assert isinstance(m, ScreenMotion), (b, m)
        assert m.inliers >= 30 and m.matches >= m.inliers
        truth = _true_motion("base", b)
        moved = lattice.apply_homography(m.homography, m.points_a)
        expected = lattice.apply_homography(truth, m.points_a)
        assert np.median(np.linalg.norm(moved - expected, axis=1)) < 1.0, b
        assert np.median(np.linalg.norm(m.points_b - expected, axis=1)) < 2.0, b


def test_screen_motion_identity_for_the_same_view() -> None:
    m = screen_motion(_gray("base"), _gray("base"), calib_config())
    assert isinstance(m, ScreenMotion)
    np.testing.assert_allclose(m.homography / m.homography[2, 2], np.eye(3), atol=0.01)
    d = m.to_dict()
    assert d["found"] is True and d["inliers"] == m.inliers and len(d["homography"]) == 3


def test_screen_motion_refuses_frames_with_no_common_ground() -> None:
    m = screen_motion(_gray("base"), _gray("far"), calib_config())
    assert isinstance(m, RegistrationFailed)
    assert m.reason in ("too-few-matches", "no-screen-motion", "too-few-inliers")
    assert "matches" in m.measured
