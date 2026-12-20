from __future__ import annotations

import sys
from pathlib import Path

import pytest

from tvw_solver.capture.steam import (
    SteamApp,
    VdfError,
    detect_engine,
    find_steam_app,
    parse_vdf,
)

MANIFEST = """\
"AppState"
{
\t"appid"\t\t"2244470"
\t"name"\t\t"Train Valley World"
\t"installdir"\t\t"Train Valley World"
\t"buildid"\t\t"16681853"
\t"LastOwner"\t\t"123"
\t"InstalledDepots"
\t{
\t\t"2244471"
\t\t{
\t\t\t"manifest"\t\t"5818056532307553990"
\t\t}
\t}
}
"""


class TestParseVdf:
    def test_nested_blocks(self) -> None:
        data = parse_vdf(MANIFEST)
        state = data["AppState"]
        assert isinstance(state, dict)
        assert state["buildid"] == "16681853"
        depots = state["InstalledDepots"]
        assert isinstance(depots, dict)
        assert depots["2244471"] == {"manifest": "5818056532307553990"}

    def test_comments_escapes_and_bare_tokens(self) -> None:
        text = '// header\n"a" { "path" "C:\\\\Steam" bare value "q" "say \\"hi\\"" }'
        assert parse_vdf(text) == {"a": {"path": "C:\\Steam", "bare": "value", "q": 'say "hi"'}}

    def test_quoted_brace_is_a_value(self) -> None:
        assert parse_vdf('"k" "{"') == {"k": "{"}

    @pytest.mark.parametrize("text", ['"a" {', '"a"', "}", '"a" "b" }', '"a', '{ "a" "b" }'])
    def test_malformed(self, text: str) -> None:
        with pytest.raises(VdfError):
            parse_vdf(text)


def _install(
    root: Path, manifest: str | None = MANIFEST, folder: str = "Train Valley World"
) -> Path:
    steamapps = root / "Steam" / "steamapps"
    game = steamapps / "common" / folder
    game.mkdir(parents=True)
    exe = game / "Train Valley World.exe"
    exe.write_bytes(b"MZ")
    if manifest is not None:
        (steamapps / "appmanifest_2244470.acf").write_text(manifest, encoding="utf-8")
    return exe


class TestFindSteamApp:
    def test_matching_manifest(self, tmp_path: Path) -> None:
        exe = _install(tmp_path)
        (exe.parent.parent.parent / "appmanifest_1.acf").write_text(
            '"AppState" { "appid" "1" "installdir" "Other" "buildid" "9" }', encoding="utf-8"
        )
        app = find_steam_app(exe)
        assert app == SteamApp(
            appid="2244470",
            buildid="16681853",
            name="Train Valley World",
            manifest="appmanifest_2244470.acf",
        )
        assert "LastOwner" not in str(app.to_dict())

    def test_installdir_matches_case_insensitively(self, tmp_path: Path) -> None:
        exe = _install(tmp_path, folder="train valley world")
        assert find_steam_app(exe) is not None

    def test_not_under_steamapps(self, tmp_path: Path) -> None:
        exe = tmp_path / "Games" / "Game.exe"
        exe.parent.mkdir()
        exe.write_bytes(b"MZ")
        assert find_steam_app(exe) is None

    def test_no_manifest(self, tmp_path: Path) -> None:
        assert find_steam_app(_install(tmp_path, manifest=None)) is None

    def test_malformed_manifest_skipped(self, tmp_path: Path) -> None:
        assert find_steam_app(_install(tmp_path, manifest='"AppState" {')) is None

    def test_manifest_without_buildid(self, tmp_path: Path) -> None:
        text = '"AppState" { "appid" "1" "installdir" "Train Valley World" }'
        assert find_steam_app(_install(tmp_path, manifest=text)) is None

    @pytest.mark.skipif(sys.platform != "win32", reason="backslash paths are only paths on Windows")
    def test_windows_style_path(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # The drive need not exist, and must not be touched: a real lookup on a disconnected
        # network drive blocks for 20-60 s. Record the folder that would be globbed instead.
        globbed: list[Path] = []

        def fake_glob(self: Path, pattern: str) -> list[Path]:
            globbed.append(self)
            return []

        monkeypatch.setattr(Path, "glob", fake_glob)
        assert find_steam_app(r"Z:\nowhere\SteamApps\Common\G\G.exe") is None
        assert globbed == [Path("Z:/nowhere/SteamApps")]


class TestDetectEngine:
    def test_unity_needs_both_files(self, tmp_path: Path) -> None:
        exe = _install(tmp_path)
        assert detect_engine(exe) == ("unknown", [])
        (exe.parent / "UnityPlayer.dll").write_bytes(b"MZ")
        assert detect_engine(exe) == ("unknown", ["UnityPlayer.dll"])
        (exe.parent / "Train Valley World_Data").mkdir()
        assert detect_engine(exe) == ("unity", ["UnityPlayer.dll", "Train Valley World_Data/"])

    def test_missing_exe_folder(self, tmp_path: Path) -> None:
        assert detect_engine(tmp_path / "missing" / "x.exe") == ("unknown", [])
