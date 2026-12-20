from __future__ import annotations

import json
from pathlib import Path

import pytest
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
