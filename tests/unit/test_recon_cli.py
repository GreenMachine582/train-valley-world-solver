from __future__ import annotations

import json
from pathlib import Path

import pytest
from capture_fakes import (
    FakeClock,
    FakeGrabber,
    FakeHotkeySource,
    FakeWindowSystem,
    gradient,
    raw_window,
)

from tvw_solver.capture.hotkeys import CAPTURE_ID, QUIT_ID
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
        self.hotkeys = FakeHotkeySource()
        self.beeps: list[bool] = []
        self.deps = Deps(
            system_factory=lambda: self.system,
            grabber_factory=lambda: self.grabber,
            hotkey_source_factory=lambda: self.hotkeys,
            beep=self.beeps.append,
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
    assert json.loads(capsys.readouterr().out)["game"]["exe_file_version"] == "unknown"


def test_env_ambiguous_window_is_unknown(capsys: pytest.CaptureFixture[str]) -> None:
    system = FakeWindowSystem(
        windows=[raw_window("Train Valley World A", hwnd=1), raw_window("Train Valley World B")]
    )
    assert Harness(system).run("env") == EXIT_OK
    assert json.loads(capsys.readouterr().out)["game"]["exe_path"] == "unknown"


def test_env_finds_process_by_name_without_window(capsys: pytest.CaptureFixture[str]) -> None:
    exe = r"C:\Games\TVW\Train Valley World.exe"
    system = FakeWindowSystem(
        windows=[],
        processes={77: "Train Valley World.exe"},
        exe_paths={77: exe},
        strings={exe: {"FileVersion": "2022.3.49.5090843"}},
    )
    assert Harness(system).run("env", "--game-version", "1.0.5") == EXIT_OK
    game = json.loads(capsys.readouterr().out)["game"]
    assert game["located_by"] == "process-name"
    assert game["pid"] == 77
    assert game["exe_path"] == exe
    assert game["exe_file_version"] == "2022.3.49.5090843"
    assert game["version"] == {"value": "1.0.5", "source": "user"}


def test_env_custom_process_name(capsys: pytest.CaptureFixture[str]) -> None:
    system = FakeWindowSystem(windows=[], processes={5: "other.exe"}, exe_paths={5: "o.exe"})
    assert Harness(system).run("env", "--process-name", "other.exe") == EXIT_OK
    assert json.loads(capsys.readouterr().out)["game"]["exe_path"] == "o.exe"


def test_env_process_name_default_is_documented_unverified(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert Harness().run("env", "--help") == EXIT_OK
    out = " ".join(capsys.readouterr().out.split())
    assert "'Train Valley World.exe', unverified" in out


def test_capture_records_user_game_version(tmp_path: Path) -> None:
    h = Harness()
    assert h.run("capture", "--label", "a", "--out", str(tmp_path), "--game-version", "1.2") == 0
    sidecar = json.loads(next(tmp_path.glob("*.json")).read_text(encoding="utf-8"))
    assert sidecar["schema"] == 2
    assert sidecar["environment"]["game"]["version"] == {"value": "1.2", "source": "user"}


def _distinct_frames(h: Harness, count: int) -> None:
    h.grabber.images = [gradient(784, 561, seed) for seed in range(count)]


class TestHotkeyCommand:
    def test_label_cycle_pairs_and_feedback(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        h = Harness()
        _distinct_frames(h, 3)
        h.hotkeys.presses = [CAPTURE_ID, CAPTURE_ID, CAPTURE_ID, QUIT_ID]
        code = h.run("hotkey", "--labels", "grid-off,grid-on", "--out", str(tmp_path))
        assert code == EXIT_OK
        sidecars = [
            json.loads(p.read_text(encoding="utf-8")) for p in sorted(tmp_path.glob("*.json"))
        ]
        assert [s["label"] for s in sidecars] == ["grid-off-001", "grid-on-001", "grid-off-002"]
        assert [s["sequence"]["pair_index"] for s in sidecars] == [1, 1, 2]
        assert sidecars[1]["sequence"]["cycle_position"] == 1
        assert h.beeps == [True, True, True]
        out = capsys.readouterr().out
        assert "press ctrl+alt+s to capture grid-off-001, ctrl+alt+q" in out
        assert sum(line.startswith("saved ") for line in out.splitlines()) == 3
        assert "(next: grid-on-002)" in out
        assert "stopped (quit-key): 3 saved" in out
        assert h.hotkeys.registered == {}

    def test_refusals_keep_the_loop_and_the_label(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        h = Harness()
        same = gradient(784, 561, 9)
        blank = RgbImage(784, 561, bytes(784 * 561 * 3))
        h.grabber.images = [same, same, blank, gradient(784, 561, 10)]
        h.hotkeys.presses = [CAPTURE_ID, CAPTURE_ID, CAPTURE_ID, CAPTURE_ID, QUIT_ID]
        assert h.run("hotkey", "--label", "lvl", "--out", str(tmp_path), "--quiet") == EXIT_OK
        labels = sorted(p.stem.split("-", 1)[1] for p in tmp_path.glob("*.png"))
        assert labels == ["lvl-001", "lvl-002"]
        out = capsys.readouterr().out
        assert "refused lvl-002: frame is identical to the previous capture" in out
        assert "refused lvl-002: every pixel" in out
        assert h.beeps == []  # --quiet

    def test_refusal_beeps_differently(self, tmp_path: Path) -> None:
        h = Harness(FakeWindowSystem(windows=[raw_window(DEFAULT_WINDOW_TITLE)], foreground=None))
        h.hotkeys.presses = [CAPTURE_ID, KeyboardInterrupt()]
        assert h.run("hotkey", "--label", "x", "--out", str(tmp_path)) == EXIT_OK
        assert h.beeps == [False]
        assert list(tmp_path.iterdir()) == []

    def test_window_missing_is_a_refusal(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        h = Harness(FakeWindowSystem(windows=[]))
        h.hotkeys.presses = [CAPTURE_ID]
        assert h.run("hotkey", "--label", "x", "--out", str(tmp_path)) == EXIT_OK
        out = capsys.readouterr().out
        assert "refused x-001: no visible window title contains" in out
        assert "stopped (message-loop-ended): 0 saved" in out

    def test_custom_keys(self, tmp_path: Path) -> None:
        h = Harness()
        h.run(
            "hotkey", "--label", "x", "--out", str(tmp_path),
            "--capture-key", "F9", "--quit-key", "shift+f9",
        )  # fmt: skip
        assert h.hotkeys.log[:2] == ["register 1 f9", "register 2 shift+f9"]

    def test_taken_key_is_a_clear_error(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        h = Harness()
        h.hotkeys.refuse = {"ctrl+alt+s": "another program has already registered it"}
        code = h.run("hotkey", "--label", "x", "--out", str(tmp_path))
        assert code == EXIT_CAPTURE_FAILED
        assert "could not register hotkey ctrl+alt+s" in capsys.readouterr().err

    @pytest.mark.parametrize(
        "argv",
        [
            ["hotkey"],
            ["hotkey", "--label", "x", "--capture-key", "s"],
            ["hotkey", "--label", "x", "--capture-key", "f9", "--quit-key", "F9"],
            ["hotkey", "--labels", "only"],
            ["hotkey", "--labels", "a,../b"],
            ["hotkey", "--label", "x", "--game-version", ""],
        ],
    )
    def test_usage_errors(self, argv: list[str], capsys: pytest.CaptureFixture[str]) -> None:
        h = Harness()
        assert h.run(*argv) == EXIT_USAGE
        assert "usage:" in capsys.readouterr().err
        assert h.hotkeys.log == []

    def test_help_warns_keys_are_consumed(self, capsys: pytest.CaptureFixture[str]) -> None:
        assert Harness().run("hotkey", "--help") == EXIT_OK
        out = capsys.readouterr().out
        assert "the game never sees it" in out
        assert "grid-off-001, grid-on-001" in out
