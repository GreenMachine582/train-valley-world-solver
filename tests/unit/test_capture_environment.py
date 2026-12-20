from __future__ import annotations

import sys

import pytest
from capture_fakes import GAME_PID, FakeWindowSystem

from tvw_solver import __version__
from tvw_solver.capture import (
    UNKNOWN,
    UnsupportedPlatformError,
    default_window_system,
    environment_info,
    find_window,
)

EXE = r"C:\Games\Game\Game.exe"


def test_display_and_solver_info() -> None:
    info = environment_info(None, FakeWindowSystem())
    display = info["display"]
    assert isinstance(display, dict)
    assert display["monitor_count"] == 2
    assert display["primary_resolution"] == [2560, 1440]
    assert display["primary_dpi"] == 144
    assert display["primary_scale"] == 1.5
    assert display["dpi_awareness"] == "per-monitor"
    assert info["solver_version"] == __version__
    assert info["os"] == FakeWindowSystem().os_version()


def test_game_unknown_without_window() -> None:
    game = environment_info(None, FakeWindowSystem())["game"]
    assert game == {"window_title": UNKNOWN, "exe_path": UNKNOWN, "file_version": UNKNOWN}


def test_game_version_from_exe() -> None:
    system = FakeWindowSystem(exe_paths={GAME_PID: EXE}, versions={EXE: "1.2.3.4"})
    window = find_window("Game", system, own_pid=1)
    game = environment_info(window, system)["game"]
    assert game == {"window_title": "Game Window", "exe_path": EXE, "file_version": "1.2.3.4"}


def test_game_version_unknown_when_exe_unreadable() -> None:
    system = FakeWindowSystem()
    window = find_window("Game", system, own_pid=1)
    game = environment_info(window, system)["game"]
    assert game == {"window_title": "Game Window", "exe_path": UNKNOWN, "file_version": UNKNOWN}


def test_game_version_unknown_when_exe_has_none() -> None:
    system = FakeWindowSystem(exe_paths={GAME_PID: EXE})
    window = find_window("Game", system, own_pid=1)
    game = environment_info(window, system)["game"]
    assert isinstance(game, dict)
    assert game["exe_path"] == EXE
    assert game["file_version"] == UNKNOWN


def test_no_primary_monitor() -> None:
    display = environment_info(None, FakeWindowSystem(monitor_list=[]))["display"]
    assert isinstance(display, dict)
    assert display["primary_resolution"] == UNKNOWN


@pytest.mark.skipif(sys.platform == "win32", reason="checks the non-Windows refusal")
def test_default_window_system_refuses_other_platforms() -> None:
    with pytest.raises(UnsupportedPlatformError):
        default_window_system()
