from __future__ import annotations

import json
from pathlib import Path

import pytest
from board_synth import SYNTH_CALIBRATION, base_view, board_frame, panned, scenery, zoomed
from grid_synth import Scene, grid_frame, plain_frame

from tvw_solver.detect_cli import EXIT_ERROR, EXIT_FOUND, EXIT_NOT_FOUND, EXIT_USAGE, main
from tvw_solver.perception.filters import save_rgb

MARGINS = {"margin_top": 8, "margin_bottom": 8, "margin_left": 8, "margin_right": 8}


@pytest.fixture
def frames(tmp_path: Path) -> dict[str, Path]:
    scene = Scene(seed=0)
    paths = {"on": tmp_path / "on.png", "off": tmp_path / "off.png", "cfg": tmp_path / "cfg.json"}
    save_rgb(paths["on"], grid_frame(scene))
    save_rgb(paths["off"], plain_frame(scene))
    paths["cfg"].write_text(json.dumps(MARGINS), encoding="utf-8")
    return paths


def test_found_prints_the_model_and_writes_overlay_and_json(
    frames: dict[str, Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    code = main(["grid", str(frames["on"]), "--config", str(frames["cfg"]), "--out", str(out)])
    assert code == EXIT_FOUND
    printed = json.loads(capsys.readouterr().out)
    assert printed["found"] is True and printed["method"] == "single-frame"
    assert len(printed["homography"]) == 3
    saved = json.loads((out / "on.grid.json").read_text(encoding="utf-8"))
    assert saved["raw_frame"] == str(frames["on"])
    assert saved["overlay"] == "on.grid-overlay.png"
    assert (out / "on.grid-overlay.png").stat().st_size > 0
    assert saved["provenance"]["config"]["margin_top"] == 8


def test_pair_mode(
    frames: dict[str, Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(
        [
            "grid",
            str(frames["on"]),
            "--reference",
            str(frames["off"]),
            "--config",
            str(frames["cfg"]),
            "--out",
            str(tmp_path / "o"),
        ]
    )
    assert code == EXIT_FOUND
    printed = json.loads(capsys.readouterr().out)
    assert printed["method"] == "pair-diff"
    assert [i["role"] for i in printed["provenance"]["inputs"]] == ["image", "reference"]


def test_not_found_exits_2_without_an_overlay(
    frames: dict[str, Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    code = main(["grid", str(frames["off"]), "--config", str(frames["cfg"]), "--out", str(out)])
    assert code == EXIT_NOT_FOUND
    printed = json.loads(capsys.readouterr().out)
    assert printed["found"] is False and printed["reason"]
    assert not (out / "off.grid-overlay.png").exists()
    assert json.loads((out / "off.grid.json").read_text(encoding="utf-8"))["overlay"] is None


def test_bad_config_key_is_an_error(frames: dict[str, Path], tmp_path: Path) -> None:
    bad = tmp_path / "bad.json"
    bad.write_text('{"min_pionts": 1}', encoding="utf-8")
    assert (
        main(["grid", str(frames["on"]), "--config", str(bad), "--out", str(tmp_path)])
        == EXIT_ERROR
    )


def test_missing_image_is_an_error(tmp_path: Path) -> None:
    assert main(["grid", str(tmp_path / "nope.png"), "--out", str(tmp_path)]) == EXIT_ERROR


def test_usage_error() -> None:
    assert main(["grid"]) == EXIT_USAGE


# --- calibrate ----------------------------------------------------------------------------


@pytest.fixture
def board_frames(tmp_path: Path) -> dict[str, Path]:
    tex = scenery(0)
    views = {
        "a": base_view(),
        "b": panned(base_view(), 3.6, -2.3),
        "c": zoomed(base_view(), 1.25),
        "far": panned(base_view(), 14.0, 0.0),  # little overlap with a: reached through mid
        "mid": panned(base_view(), 7.0, 0.0),
    }
    paths = {k: tmp_path / f"{k}.png" for k in views}
    for k, h in views.items():
        save_rgb(paths[k], board_frame(tex, h, noise_seed=sum(map(ord, k))))
    paths["plain"] = tmp_path / "plain.png"
    save_rgb(paths["plain"], board_frame(tex, base_view(), line_contrast=0, crossing_contrast=0))
    paths["cfg"] = tmp_path / "cfg.json"
    paths["cfg"].write_text(json.dumps(MARGINS), encoding="utf-8")
    paths["ccfg"] = tmp_path / "ccfg.json"
    paths["ccfg"].write_text(json.dumps(SYNTH_CALIBRATION), encoding="utf-8")
    return paths


def _calibrate(paths: dict[str, Path], frames: list[str], out: Path, *extra: str) -> int:
    return main(
        [
            "calibrate",
            *(str(paths[f]) for f in frames),
            "--config",
            str(paths["cfg"]),
            "--calibration-config",
            str(paths["ccfg"]),
            "--out",
            str(out),
            *extra,
        ]
    )


def test_calibrate_writes_profile_and_labelled_overlays(
    board_frames: dict[str, Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    assert _calibrate(board_frames, ["a", "b", "c"], out) == EXIT_FOUND
    summary = json.loads(capsys.readouterr().out)
    assert summary["reference"] == "a" and summary["failed"] == []
    assert [f["frame_id"] for f in summary["calibrated"]] == ["a", "b", "c"]
    profile = json.loads((out / "calibration.json").read_text(encoding="utf-8"))
    assert profile["kind"] == "tvw-board-calibration"
    assert profile["config"]["orb_features"] == 1500
    assert profile["grid_config"]["margin_top"] == 8
    for k in ("a", "b", "c"):
        assert (out / f"{k}.board-overlay.png").stat().st_size > 0


def test_calibrate_reference_goes_first(
    board_frames: dict[str, Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = _calibrate(
        board_frames, ["a", "b"], tmp_path / "o", "--reference", str(board_frames["b"])
    )
    assert code == EXIT_FOUND
    summary = json.loads(capsys.readouterr().out)
    assert summary["reference"] == "b"
    assert [f["frame_id"] for f in summary["calibrated"]] == ["b", "a"]


def test_calibrate_lists_failures_and_exits_2(
    board_frames: dict[str, Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = _calibrate(board_frames, ["a", "plain", "b"], tmp_path / "o")
    assert code == EXIT_NOT_FOUND
    captured = capsys.readouterr()
    summary = json.loads(captured.out)
    assert [f["frame_id"] for f in summary["failed"]] == ["plain"]
    assert summary["failed"][0]["reason"] == "grid-not-found"
    assert "plain: grid-not-found" in captured.err
    assert not (tmp_path / "o" / "plain.board-overlay.png").exists()


def test_calibrate_stops_when_the_explicit_reference_fails(
    board_frames: dict[str, Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = _calibrate(
        board_frames, ["a", "b"], tmp_path / "o", "--reference", str(board_frames["plain"])
    )
    assert code == EXIT_NOT_FOUND
    summary = json.loads(capsys.readouterr().out)
    assert summary["calibrated"] == [] and summary["not_attempted"] == ["a", "b"]


def test_calibrate_retries_a_frame_reached_through_a_later_one(
    board_frames: dict[str, Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "o"
    assert _calibrate(board_frames, ["a", "far", "mid"], out) == EXIT_FOUND
    summary = json.loads(capsys.readouterr().out)
    placed = {f["frame_id"]: f for f in summary["calibrated"]}
    assert list(placed) == ["a", "mid", "far"] and summary["failed"] == []
    assert placed["far"]["registered_against"] == "mid"
    assert (out / "far.board-overlay.png").stat().st_size > 0


def test_calibrate_no_retry_leaves_the_failure(
    board_frames: dict[str, Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = _calibrate(board_frames, ["a", "far", "mid"], tmp_path / "o", "--no-retry")
    assert code == EXIT_NOT_FOUND
    summary = json.loads(capsys.readouterr().out)
    assert [f["frame_id"] for f in summary["failed"]] == ["far"]
    assert summary["failed"][0]["reason"] == "registration-failed"


def test_calibrate_missing_frame_is_an_error(board_frames: dict[str, Path], tmp_path: Path) -> None:
    board_frames["gone"] = tmp_path / "gone.png"
    assert _calibrate(board_frames, ["a", "gone"], tmp_path / "o") == EXIT_ERROR
    assert not (tmp_path / "o" / "calibration.json").exists()


def test_calibrate_usage_error() -> None:
    assert main(["calibrate"]) == EXIT_USAGE
