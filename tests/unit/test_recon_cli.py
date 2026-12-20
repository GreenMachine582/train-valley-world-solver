from __future__ import annotations

import json
from pathlib import Path

import pytest
from capture_fakes import FakeClock, FakeGrabber, FakeWindowSystem, raw_window

from tvw_solver.capture.models import RgbImage
from tvw_solver.recon_cli import (
    DEFAULT_WINDOW_TITLE,
    EXIT_CAPTURE_FAILED,
    EXIT_OK,
    EXIT_USAGE,
    Deps,
    build_parser,
    main,
)


class Harness:
    def __init__(self, system: FakeWindowSystem | None = None) -> None:
        self.system = system or FakeWindowSystem(windows=[raw_window(DEFAULT_WINDOW_TITLE)])
        self.grabber = FakeGrabber()
        self.sleeps: list[float] = []
        self.deps = Deps(
            system_factory=lambda: self.system,
            grabber_factory=lambda: self.grabber,
            sleep=self.sleeps.append,
            clock=FakeClock(),
        )

    def run(self, *argv: str) -> int:
        return main(list(argv), self.deps)


@pytest.fixture(autouse=True)
def _own_pid(monkeypatch: pytest.MonkeyPatch) -> None:
    # The fake game window must not look like this test process's own window.
    monkeypatch.setattr("os.getpid", lambda: 1)


def test_capture_writes_files_to_session_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    h = Harness()
    assert h.run("capture", "--label", "menu", "--delay", "2.5") == EXIT_OK
    out_dir = tmp_path / "experiments" / "recon" / "2026-12-20"
    files = sorted(p.name for p in out_dir.iterdir())
    # The fake clock ticks once for the session name, then once for the frame.
    assert files == ["20261220T013046.123Z-menu.json", "20261220T013046.123Z-menu.png"]
    assert h.sleeps == [2.5]
    printed = capsys.readouterr().out.split()
    assert [Path(p).name for p in printed] == [files[1], files[0]]
    sidecar = json.loads((out_dir / files[0]).read_text(encoding="utf-8"))
    assert sidecar["session"] == "2026-12-20"
    assert sidecar["environment"]["os"]["platform"] == "FakeOS-1"


def test_capture_custom_out_session_title_region(tmp_path: Path) -> None:
    h = Harness(FakeWindowSystem(windows=[raw_window("Notepad")]))
    code = h.run(
        "capture",
        "--label",
        "n1",
        "--window-title",
        "notepad",
        "--out",
        str(tmp_path),
        "--session",
        "trial-1",
        "--region",
        "window",
    )
    assert code == EXIT_OK
    sidecar = json.loads(next(tmp_path.glob("*.json")).read_text(encoding="utf-8"))
    assert sidecar["session"] == "trial-1"
    assert sidecar["region"] == "window"
    assert h.sleeps == []


def test_capture_window_not_found(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    h = Harness(FakeWindowSystem(windows=[]))
    assert h.run("capture", "--label", "x", "--out", str(tmp_path)) == EXIT_CAPTURE_FAILED
    assert "no visible window title contains" in capsys.readouterr().err
    assert list(tmp_path.iterdir()) == []


def test_capture_minimised(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    h = Harness(FakeWindowSystem(windows=[raw_window(DEFAULT_WINDOW_TITLE, minimised=True)]))
    assert h.run("capture", "--label", "x", "--out", str(tmp_path)) == EXIT_CAPTURE_FAILED
    assert "minimised" in capsys.readouterr().err
    assert list(tmp_path.iterdir()) == []


def test_capture_background_refused_then_allowed(tmp_path: Path) -> None:
    system = FakeWindowSystem(windows=[raw_window(DEFAULT_WINDOW_TITLE)], foreground=None)
    h = Harness(system)
    assert h.run("capture", "--label", "x", "--out", str(tmp_path)) == EXIT_CAPTURE_FAILED
    assert list(tmp_path.iterdir()) == []
    args = ("capture", "--label", "x", "--out", str(tmp_path), "--allow-background")
    assert h.run(*args) == EXIT_OK


def test_capture_stale_across_runs(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    h = Harness()
    assert h.run("capture", "--label", "a", "--out", str(tmp_path)) == EXIT_OK
    assert h.run("capture", "--label", "b", "--out", str(tmp_path)) == EXIT_CAPTURE_FAILED
    assert "identical to the previous capture" in capsys.readouterr().err
    assert len(list(tmp_path.glob("*.png"))) == 1


def test_capture_blank_frame_not_saved(tmp_path: Path) -> None:
    h = Harness()
    h.grabber.images = [RgbImage(784, 561, bytes(784 * 561 * 3))]
    assert h.run("capture", "--label", "x", "--out", str(tmp_path)) == EXIT_CAPTURE_FAILED
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(
    "argv",
    [
        [],
        ["capture"],
        ["capture", "--label", "bad label"],
        ["capture", "--label", "../x"],
        ["capture", "--label", "ok", "--delay", "-1"],
        ["capture", "--label", "ok", "--delay", "soon"],
        ["capture", "--label", "ok", "--session", "a/b"],
        ["capture", "--label", "ok", "--region", "screen"],
        ["unknown"],
    ],
)
def test_usage_errors(argv: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    assert Harness().run(*argv) == EXIT_USAGE
    assert "usage:" in capsys.readouterr().err


def test_help_exits_zero(capsys: pytest.CaptureFixture[str]) -> None:
    assert Harness().run("--help") == EXIT_OK
    assert "tvw-recon" in capsys.readouterr().out


def test_default_window_title_is_documented_unverified(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert Harness().run("capture", "--help") == EXIT_OK
    assert "unverified" in capsys.readouterr().out
    assert build_parser().prog == "tvw-recon"


def test_env_prints_json(capsys: pytest.CaptureFixture[str]) -> None:
    assert Harness().run("env") == EXIT_OK
    data = json.loads(capsys.readouterr().out)
    assert data["game"]["window_title"] == DEFAULT_WINDOW_TITLE
    assert data["display"]["monitor_count"] == 2


def test_env_without_game_window(capsys: pytest.CaptureFixture[str]) -> None:
    assert Harness(FakeWindowSystem(windows=[])).run("env") == EXIT_OK
    assert json.loads(capsys.readouterr().out)["game"]["file_version"] == "unknown"


def test_env_ambiguous_window_is_unknown(capsys: pytest.CaptureFixture[str]) -> None:
    system = FakeWindowSystem(
        windows=[raw_window("Train Valley World A", hwnd=1), raw_window("Train Valley World B")]
    )
    assert Harness(system).run("env") == EXIT_OK
    assert json.loads(capsys.readouterr().out)["game"]["exe_path"] == "unknown"
