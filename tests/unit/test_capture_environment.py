from __future__ import annotations

import sys
from pathlib import Path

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
from tvw_solver.capture.environment import game_info, game_version, locate_game_process

EXE = r"C:\Games\Game\Game.exe"
UNITY_STRINGS = {"FileVersion": "2022.3.49.5090843", "ProductVersion": "2022.3.49f1 (4dae1bb8668d)"}


def _game(system: FakeWindowSystem, **kwargs: str) -> dict[str, object]:
    window = find_window("Game", system, own_pid=1)
    info = environment_info(window, system, **kwargs)["game"]
    assert isinstance(info, dict)
    return info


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


def test_game_unknown_without_window_or_process() -> None:
    game = environment_info(None, FakeWindowSystem())["game"]
    assert game == {
        "located_by": "none",
        "window_title": UNKNOWN,
        "pid": UNKNOWN,
        "exe_path": UNKNOWN,
        "exe_file_version": UNKNOWN,
        "exe_fixed_file_version": UNKNOWN,
        "exe_product_version": UNKNOWN,
        "exe_product_name": UNKNOWN,
        "exe_company_name": UNKNOWN,
        "engine": UNKNOWN,
        "engine_evidence": [],
        "steam": UNKNOWN,
        "version": {"value": UNKNOWN, "source": UNKNOWN},
    }


def test_exe_version_resource_recorded_as_the_exe_s() -> None:
    system = FakeWindowSystem(
        exe_paths={GAME_PID: EXE},
        versions={EXE: "2022.3.49.44571"},  # VS_FIXEDFILEINFO: build cut to 16 bits
        strings={EXE: {**UNITY_STRINGS, "ProductName": "", "CompanyName": ""}},
    )
    game = _game(system)
    assert game["located_by"] == "window"
    assert game["pid"] == GAME_PID
    assert game["window_title"] == "Game Window"
    assert game["exe_path"] == EXE
    # The build number 5090843 is over 65535: the string keeps it, the fixed info can't.
    assert game["exe_file_version"] == "2022.3.49.5090843"
    assert game["exe_fixed_file_version"] == "2022.3.49.44571"
    assert game["exe_product_version"] == "2022.3.49f1 (4dae1bb8668d)"
    assert game["exe_product_name"] == ""
    assert game["exe_company_name"] == ""
    assert game["engine"] == UNKNOWN  # no Unity files at a fake path
    assert game["version"] == {"value": UNKNOWN, "source": UNKNOWN}
    assert "file_version" not in game


def test_exe_without_version_strings() -> None:
    system = FakeWindowSystem(exe_paths={GAME_PID: EXE}, versions={EXE: "1.2.3.4"})
    game = _game(system)
    assert game["exe_file_version"] == UNKNOWN
    assert game["exe_fixed_file_version"] == "1.2.3.4"


def test_exe_unreadable() -> None:
    game = _game(FakeWindowSystem())
    assert game["located_by"] == "window"
    assert game["exe_path"] == UNKNOWN
    assert game["exe_file_version"] == UNKNOWN


def test_user_game_version_wins() -> None:
    game = _game(FakeWindowSystem(), user_version="1.0.5")
    assert game["version"] == {"value": "1.0.5", "source": "user"}


def _steam_install(root: Path) -> str:
    steamapps = root / "steamapps"
    game_dir = steamapps / "common" / "TVW"
    game_dir.mkdir(parents=True)
    (game_dir / "UnityPlayer.dll").write_bytes(b"MZ")
    (game_dir / "Game_Data").mkdir()
    (steamapps / "appmanifest_7.acf").write_text(
        '"AppState" { "appid" "7" "name" "G" "installdir" "TVW" "buildid" "42" }',
        encoding="utf-8",
    )
    return str(game_dir / "Game.exe")


def test_steam_build_and_unity_engine(tmp_path: Path) -> None:
    exe = _steam_install(tmp_path)
    game = _game(FakeWindowSystem(exe_paths={GAME_PID: exe}))
    assert game["engine"] == "unity"
    assert game["engine_evidence"] == ["UnityPlayer.dll", "Game_Data/"]
    assert game["steam"] == {
        "appid": "7",
        "buildid": "42",
        "name": "G",
        "manifest": "appmanifest_7.acf",
    }
    assert game["version"] == {"value": "42", "source": "steam-appmanifest", "steam_appid": "7"}


def test_user_version_wins_over_steam_but_steam_still_recorded(tmp_path: Path) -> None:
    exe = _steam_install(tmp_path)
    game = _game(FakeWindowSystem(exe_paths={GAME_PID: exe}), user_version="v2")
    assert game["version"] == {"value": "v2", "source": "user"}
    assert isinstance(game["steam"], dict)


class TestLocateByProcessName:
    def test_found_by_name_without_window(self) -> None:
        system = FakeWindowSystem(
            windows=[],
            processes={7: "Game.EXE", 8: "other.exe"},
            exe_paths={7: EXE},
            strings={EXE: UNITY_STRINGS},
        )
        game = game_info(None, system, process_name="game.exe", own_pid=1)
        assert game["located_by"] == "process-name"
        assert game["pid"] == 7
        assert game["window_title"] == UNKNOWN
        assert game["exe_path"] == EXE
        assert game["exe_file_version"] == "2022.3.49.5090843"

    def test_window_preferred_over_process_name(self) -> None:
        system = FakeWindowSystem(processes={7: "game.exe"})
        window = find_window("Game", system, own_pid=1)
        assert locate_game_process(window, system, "game.exe") == (GAME_PID, "window")

    def test_ambiguous_or_missing_process(self) -> None:
        system = FakeWindowSystem(processes={7: "game.exe", 8: "game.exe"})
        assert locate_game_process(None, system, "game.exe", own_pid=1) == (None, "none")
        assert locate_game_process(None, system, "nope.exe", own_pid=1) == (None, "none")
        assert locate_game_process(None, system, None) == (None, "none")

    def test_own_process_skipped(self) -> None:
        system = FakeWindowSystem(processes={1: "python.exe"})
        assert locate_game_process(None, system, "python.exe", own_pid=1) == (None, "none")


def test_game_version_helper() -> None:
    assert game_version(None, None) == {"value": UNKNOWN, "source": UNKNOWN}


def test_no_primary_monitor() -> None:
    display = environment_info(None, FakeWindowSystem(monitor_list=[]))["display"]
    assert isinstance(display, dict)
    assert display["primary_resolution"] == UNKNOWN


@pytest.mark.skipif(sys.platform == "win32", reason="checks the non-Windows refusal")
def test_default_window_system_refuses_other_platforms() -> None:
    with pytest.raises(UnsupportedPlatformError):
        default_window_system()
