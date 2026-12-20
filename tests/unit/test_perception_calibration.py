"""Board calibration on synthetic boards with a known answer (see board_synth.py)."""

from __future__ import annotations

import json
from dataclasses import replace
from functools import cache
from pathlib import Path

import numpy as np
import pytest
from board_synth import (
    base_view,
    board_frame,
    calib_config,
    lattice_shift,
    panned,
    periodic_scenery,
    scenery,
    zoomed,
)
from grid_synth import synth_config

from tvw_solver.perception import (
    BoardCalibration,
    CalibrationConfig,
    CalibrationFailed,
    CanonicalAxesError,
    FrameCalibration,
    GridModel,
    LatticeOffset,
    RegistrationFailed,
    canonicalise,
    detect_grid,
    is_canonical,
    lattice,
    register,
)
from tvw_solver.perception.calibration import _SYMMETRIES, register_lattices
from tvw_solver.perception.filters import save_rgb, to_gray
from tvw_solver.perception.overlay import render_board_overlay

VIEWS: dict[str, np.ndarray] = {
    "base": base_view(),
    "pan": panned(base_view(), 3.6, -2.3),  # beyond half a cell on both axes
    "small-pan": panned(base_view(), 0.3, 0.2),
    "zoom-in": zoomed(base_view(), 1.25),
    "pan-zoom-out": zoomed(panned(base_view(), -1.7, 2.6), 0.85),
    "pan-7": panned(base_view(), 7.0, 0.0),
    "pan-14": panned(base_view(), 14.0, 0.0),  # little overlap with base
}


@cache
def _frame(view: str, periodic: bool = False) -> np.ndarray:
    tex = periodic_scenery() if periodic else scenery(0)
    seed = sorted(VIEWS).index(view)
    return board_frame(tex, VIEWS[view], noise_seed=seed)


@cache
def _model(view: str, periodic: bool = False) -> GridModel:
    m = detect_grid(_frame(view, periodic), config=synth_config())
    assert isinstance(m, GridModel), m.to_dict()
    return canonicalise(m)


def _expected(a: str, b: str, periodic: bool = False) -> tuple[int, int]:
    ca = lattice_shift(np.asarray(_model(a, periodic).homography), VIEWS[a])
    cb = lattice_shift(np.asarray(_model(b, periodic).homography), VIEWS[b])
    return cb[0] - ca[0], cb[1] - ca[1]


# --- canonical axes -----------------------------------------------------------------------


def test_detected_models_are_already_canonical() -> None:
    m = _model("base")
    assert is_canonical(m)
    assert canonicalise(m) is m


@pytest.mark.parametrize("k", range(8))
def test_canonicalise_undoes_every_lattice_symmetry(k: int) -> None:
    m = _model("base")
    t3 = np.eye(3)
    t3[:2, :2] = _SYMMETRIES[k]
    h = np.asarray(m.homography) @ t3
    u0, u1, v0, v1 = m.region_uv
    corners = np.array([[u0, v0], [u1, v1]]) @ np.linalg.inv(_SYMMETRIES[k]).T
    scrambled = replace(
        m,
        homography=tuple(tuple(float(c) for c in r) for r in h),
        region_uv=(
            int(corners[:, 0].min()),
            int(corners[:, 0].max()),
            int(corners[:, 1].min()),
            int(corners[:, 1].max()),
        ),
    )
    fixed = canonicalise(scrambled)
    assert is_canonical(fixed)
    np.testing.assert_allclose(np.asarray(fixed.homography), np.asarray(m.homography), atol=1e-9)
    assert fixed.region_uv == m.region_uv


def test_canonicalise_refuses_axes_near_screen_vertical() -> None:
    m = _model("base")
    # Rotate the screen by 50 degrees: the families then sit near 90 and -10 degrees.
    r = np.radians(50.0)
    rot = np.array([[np.cos(r), -np.sin(r), 0.0], [np.sin(r), np.cos(r), 0.0], [0.0, 0.0, 1.0]])
    tilted = replace(
        m, homography=tuple(tuple(float(c) for c in row) for row in rot @ m.homography)
    )
    with pytest.raises(CanonicalAxesError):
        canonicalise(tilted)


# --- registration -------------------------------------------------------------------------


@pytest.mark.parametrize("view", ["pan", "small-pan", "zoom-in", "pan-zoom-out", "pan-7"])
def test_register_recovers_the_exact_offset(view: str) -> None:
    r = register(_model("base"), _frame("base"), _model(view), _frame(view), calib_config())
    assert isinstance(r, LatticeOffset), r.to_dict()
    assert (r.du, r.dv) == _expected("base", view)
    e = r.evidence
    assert e.supporting >= 30 and e.second_votes * 5 <= e.votes
    assert e.margin_cells > 0.4 and e.residual_cells < 0.1
    np.testing.assert_allclose(np.asarray(e.axis_matrix), np.eye(2), atol=0.05)


def test_register_is_antisymmetric() -> None:
    cfg = calib_config()
    ab = register(_model("base"), _frame("base"), _model("pan"), _frame("pan"), cfg)
    ba = register(_model("pan"), _frame("pan"), _model("base"), _frame("base"), cfg)
    assert isinstance(ab, LatticeOffset) and isinstance(ba, LatticeOffset)
    assert (ab.du, ab.dv) == (-ba.du, -ba.dv)


def test_register_refuses_too_little_overlap() -> None:
    r = register(_model("base"), _frame("base"), _model("pan-14"), _frame("pan-14"), calib_config())
    assert isinstance(r, RegistrationFailed)
    assert r.reason in ("too-few-matches", "too-few-inliers"), r.to_dict()


@pytest.mark.parametrize("view", ["pan", "pan-7"])
def test_register_refuses_a_repeating_texture(view: str) -> None:
    # Every cell looks the same, so no offset can be told from another: refuse, never guess.
    r = register(
        _model("base", True),
        _frame("base", True),
        _model(view, True),
        _frame(view, True),
        calib_config(),
    )
    assert isinstance(r, RegistrationFailed), r.to_dict()


def test_register_refuses_an_offset_halfway_between_integers() -> None:
    mb = _model("pan")
    h = np.asarray(mb.homography) @ np.array([[1.0, 0, 0.5], [0, 1, 0.0], [0, 0, 1]])
    r = register_lattices(
        np.asarray(_model("base").homography),
        to_gray(_frame("base")),
        h,
        to_gray(_frame("pan")),
        calib_config(),
    )
    assert isinstance(r, RegistrationFailed)
    assert r.reason in ("ambiguous-offset", "too-few-supporting", "residual-too-high"), r.to_dict()


def test_register_refuses_a_rotated_lattice() -> None:
    mb = _model("pan")
    quarter = np.array([[0.0, -1, 0], [1, 0, 0], [0, 0, 1]])
    r = register_lattices(
        np.asarray(_model("base").homography),
        to_gray(_frame("base")),
        np.asarray(mb.homography) @ quarter,
        to_gray(_frame("pan")),
        calib_config(),
    )
    assert isinstance(r, RegistrationFailed) and r.reason == "axes-disagree", r.to_dict()


def test_register_refuses_a_non_canonical_model() -> None:
    mb = _model("pan")
    flipped = replace(
        mb,
        homography=tuple(
            tuple(float(c) for c in row)
            for row in np.asarray(mb.homography) @ np.diag([-1.0, 1.0, 1.0])
        ),
    )
    r = register(_model("base"), _frame("base"), flipped, _frame("pan"), calib_config())
    assert isinstance(r, RegistrationFailed) and r.reason == "axes-not-canonical"


def test_register_is_deterministic() -> None:
    cfg = calib_config()
    a = register(_model("base"), _frame("base"), _model("zoom-in"), _frame("zoom-in"), cfg)
    b = register(_model("base"), _frame("base"), _model("zoom-in"), _frame("zoom-in"), cfg)
    assert a == b


def test_calibration_config_refuses_unknown_keys() -> None:
    with pytest.raises(ValueError, match="min_inlers"):
        CalibrationConfig.from_dict({"min_inlers": 3})


# --- board calibration --------------------------------------------------------------------


def _session(
    views: list[str],
) -> tuple[BoardCalibration, list[FrameCalibration | CalibrationFailed]]:
    cal = BoardCalibration(calib_config(), synth_config())
    return cal, [cal.add_frame(_frame(v), frame_id=v) for v in views]


def test_board_frame_is_anchored_to_the_reference() -> None:
    cal, results = _session(["base", "pan", "zoom-in", "pan-zoom-out"])
    assert all(isinstance(r, FrameCalibration) for r in results)
    assert cal.reference_id == "base"
    c_ref = lattice_shift(np.asarray(_model("base").homography), VIEWS["base"])
    probe = np.array([[2.0, 3.0], [5.5, 1.25], [8.0, 6.0]])
    for r in results:
        assert isinstance(r, FrameCalibration)
        got = np.array([r.board_to_screen(u, v) for u, v in probe])
        # Board coordinates are the reference's lattice coordinates: true board = board - c_ref.
        want = lattice.apply_homography(VIEWS[r.frame_id], probe - c_ref)
        np.testing.assert_allclose(got, want, atol=0.5)
        x, y = got[1]
        assert r.board_cell_at(x, y) == (5, 1)
        np.testing.assert_allclose(r.screen_to_board(x, y), (5.5, 1.25), atol=0.02)


def test_a_frame_beyond_the_reference_chains_through_the_last_good_frame() -> None:
    cal, results = _session(["base", "pan-7", "pan-14"])
    last = results[-1]
    assert isinstance(last, FrameCalibration), last
    assert last.registered_against == "pan-7"
    c_ref = lattice_shift(np.asarray(_model("base").homography), VIEWS["base"])
    probe = np.array([[17.0, 4.0]]) + c_ref  # a board point inside the pan-14 view
    want = lattice.apply_homography(VIEWS["pan-14"], probe - c_ref)[0]
    np.testing.assert_allclose(last.board_to_screen(*probe[0]), want, atol=0.5)


def test_a_frame_without_the_grid_fails_and_is_recorded() -> None:
    cal = BoardCalibration(calib_config(), synth_config())
    cal.add_frame(_frame("base"), frame_id="base")
    plain = board_frame(scenery(0), VIEWS["pan"], line_contrast=0.0, crossing_contrast=0.0)
    r = cal.add_frame(plain, frame_id="plain")
    assert isinstance(r, CalibrationFailed) and r.reason == "grid-not-found"
    assert cal.failures == [r] and "plain" not in cal.frames


def test_a_frame_with_no_overlap_and_no_chain_fails_with_the_attempts() -> None:
    cal, results = _session(["base", "pan-14"])
    r = results[-1]
    assert isinstance(r, CalibrationFailed) and r.reason == "registration-failed"
    assert [a for a, _ in r.attempts] == ["base"]


def test_retry_places_a_frame_reached_through_a_frame_added_after_it() -> None:
    cal, results = _session(["base", "pan-14", "pan-7"])
    assert isinstance(results[1], CalibrationFailed)
    assert isinstance(results[2], FrameCalibration)
    placed = cal.retry_failed({"pan-14": _frame("pan-14")})
    assert [p.frame_id for p in placed] == ["pan-14"] and cal.failures == []
    far = cal.frames["pan-14"]
    assert far.registered_against == "pan-7"
    c_ref = lattice_shift(np.asarray(_model("base").homography), VIEWS["base"])
    probe = np.array([17.0, 4.0]) + c_ref
    want = lattice.apply_homography(VIEWS["pan-14"], (probe - c_ref)[None, :])[0]
    np.testing.assert_allclose(far.board_to_screen(*probe), want, atol=0.5)


def test_retry_leaves_frames_without_an_image_or_the_grid_alone() -> None:
    cal, _ = _session(["base", "pan-14"])
    plain = board_frame(scenery(0), VIEWS["pan"], line_contrast=0.0, crossing_contrast=0.0)
    cal.add_frame(plain, frame_id="plain")
    before = list(cal.failures)
    # pan-14 has no image to retry with; plain has no grid lines, which a retry cannot change.
    assert cal.retry_failed({"plain": plain}) == []
    assert cal.failures == before


def test_retry_that_still_fails_keeps_one_failure_with_the_latest_attempts() -> None:
    cal, _ = _session(["base", "pan-14"])
    assert cal.retry_failed({"pan-14": _frame("pan-14")}) == []
    assert [f.frame_id for f in cal.failures] == ["pan-14"]
    assert cal.failures[0].reason == "registration-failed"


def test_duplicate_frame_id_is_refused() -> None:
    cal, _ = _session(["base"])
    r = cal.add_frame(_frame("pan"), frame_id="base")
    assert isinstance(r, CalibrationFailed) and r.reason == "duplicate-frame-id"


def test_profile_round_trip_and_continuing_after_load(tmp_path: Path) -> None:
    paths = {v: tmp_path / f"{v}.png" for v in ("base", "pan", "zoom-in")}
    for v, p in paths.items():
        save_rgb(p, _frame(v))
    cal = BoardCalibration(calib_config(), synth_config())
    cal.add_frame(_frame("base"), path=paths["base"])
    cal.add_frame(_frame("pan"), path=paths["pan"])
    profile = tmp_path / "out" / "calibration.json"
    cal.save(profile)
    data = json.loads(profile.read_text(encoding="utf-8"))
    assert data["kind"] == "tvw-board-calibration" and data["board"]["reference"] == "base"
    assert len(data["frames"][1]["board_to_screen"]) == 3

    loaded = BoardCalibration.load(profile)
    assert loaded.frames == cal.frames and loaded.config == cal.config
    r = loaded.add_frame(_frame("zoom-in"), path=paths["zoom-in"])
    assert isinstance(r, FrameCalibration), r
    fresh = cal.add_frame(_frame("zoom-in"), path=paths["zoom-in"])
    assert isinstance(fresh, FrameCalibration) and fresh.offset == r.offset


def test_continuing_after_load_refuses_when_the_anchor_image_is_gone(tmp_path: Path) -> None:
    p = tmp_path / "base.png"
    save_rgb(p, _frame("base"))
    cal = BoardCalibration(calib_config(), synth_config())
    cal.add_frame(_frame("base"), path=p)
    cal.save(tmp_path / "calibration.json")
    p.unlink()
    loaded = BoardCalibration.load(tmp_path / "calibration.json")
    r = loaded.add_frame(_frame("pan"), frame_id="pan")
    assert isinstance(r, CalibrationFailed) and r.reason == "anchor-unavailable"


def test_load_refuses_another_kind_of_json(tmp_path: Path) -> None:
    p = tmp_path / "x.json"
    p.write_text('{"kind": "something-else"}', encoding="utf-8")
    with pytest.raises(ValueError, match="not a board calibration profile"):
        BoardCalibration.load(p)


def test_board_overlay_draws_labels() -> None:
    _, results = _session(["base", "pan"])
    r = results[1]
    assert isinstance(r, FrameCalibration)
    out = render_board_overlay(_frame("pan"), r, stride=3)
    assert out.shape == _frame("pan").shape
    assert int(np.count_nonzero(np.any(out != _frame("pan"), axis=2))) > 1000
