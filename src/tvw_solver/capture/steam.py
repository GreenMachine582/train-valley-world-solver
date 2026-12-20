"""Read-only facts about the game's install: its Steam build and its engine.

The game executable's version resource is not the game's version: on the install checked on
2026-12-20 it was the Unity player's (FileVersion ``2022.3.49.5090843``, ProductVersion
``2022.3.49f1 (4dae1bb8668d)``, empty ProductName and CompanyName). So the game version comes from
the user (``--game-version``) or from Steam's app manifest, never from the exe.

Steam keeps one ``steamapps/appmanifest_<appid>.acf`` per installed app, in Valve's text KeyValues
("VDF") format. Its ``installdir`` names the folder under ``steamapps/common`` and ``buildid`` the
installed build. Only those keys plus ``appid`` and ``name`` are read: the manifest also holds the
owner's Steam account id, which is never recorded.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

VdfValue = str | dict[str, "VdfValue"]

_ESCAPES = {"n": "\n", "t": "\t", "\\": "\\", '"': '"'}


class VdfError(ValueError):
    """Text that isn't valid KeyValues."""


_OPEN, _CLOSE, _STRING = "open", "close", "string"


def _tokens(text: str) -> list[tuple[str, str]]:
    """``(kind, text)`` pairs: braces, and strings (quoted or bare)."""
    out: list[tuple[str, str]] = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c.isspace():
            i += 1
        elif text.startswith("//", i):
            end = text.find("\n", i)
            i = n if end < 0 else end + 1
        elif c in "{}":
            out.append((_OPEN if c == "{" else _CLOSE, c))
            i += 1
        elif c == '"':
            i += 1
            buf: list[str] = []
            while True:
                if i >= n:
                    raise VdfError("unterminated string")
                c = text[i]
                if c == '"':
                    i += 1
                    break
                if c == "\\" and i + 1 < n:
                    buf.append(_ESCAPES.get(text[i + 1], "\\" + text[i + 1]))
                    i += 2
                    continue
                buf.append(c)
                i += 1
            out.append((_STRING, "".join(buf)))
        else:  # a bare token, up to whitespace, a brace or a quote
            start = i
            while i < n and not text[i].isspace() and text[i] not in '{}"':
                i += 1
            out.append((_STRING, text[start:i]))
    return out


def parse_vdf(text: str) -> dict[str, VdfValue]:
    """Parse KeyValues text into nested dicts of strings. Later duplicate keys win."""
    tokens = _tokens(text)
    pos = 0

    def block(top: bool) -> dict[str, VdfValue]:
        nonlocal pos
        result: dict[str, VdfValue] = {}
        while True:
            if pos >= len(tokens):
                if top:
                    return result
                raise VdfError("missing '}'")
            kind, key = tokens[pos]
            pos += 1
            if kind == _CLOSE:
                if top:
                    raise VdfError("unexpected '}'")
                return result
            if kind != _STRING:
                raise VdfError("expected a key, got '{'")
            if pos >= len(tokens) or tokens[pos][0] == _CLOSE:
                raise VdfError(f"key {key!r} has no value")
            kind, value = tokens[pos]
            pos += 1
            result[key] = block(top=False) if kind == _OPEN else value

    return block(top=True)


@dataclass(frozen=True)
class SteamApp:
    """The Steam app whose install folder holds the game executable."""

    appid: str
    buildid: str
    name: str | None
    manifest: str

    def to_dict(self) -> dict[str, object]:
        return {
            "appid": self.appid,
            "buildid": self.buildid,
            "name": self.name,
            "manifest": self.manifest,
        }


def _install_location(exe_path: Path) -> tuple[Path, str] | None:
    """``(steamapps folder, install dir name)`` if the exe is under ``steamapps/common/<dir>``."""
    parts = exe_path.parts
    for i in range(len(parts) - 2, 0, -1):
        if parts[i].casefold() == "common" and parts[i - 1].casefold() == "steamapps":
            if i + 1 >= len(parts) - 1:  # the exe sits directly in common/
                return None
            return Path(*parts[:i]), parts[i + 1]
    return None


def find_steam_app(exe_path: str | Path) -> SteamApp | None:
    """The app manifest whose ``installdir`` holds ``exe_path``, or ``None``.

    Reads only ``steamapps/appmanifest_*.acf`` files next to the ``common`` folder containing
    the exe; unreadable or malformed manifests are skipped with a warning.
    """
    location = _install_location(Path(exe_path))
    if location is None:
        return None
    steamapps, install_dir = location
    try:
        manifests = sorted(steamapps.glob("appmanifest_*.acf"))
    except OSError:
        return None
    for manifest in manifests:
        try:
            state = parse_vdf(manifest.read_text(encoding="utf-8", errors="replace")).get(
                "AppState"
            )
        except (OSError, VdfError) as exc:
            log.warning(
                "unreadable Steam manifest %s: %s",
                manifest,
                exc,
                extra={"event": "steam_manifest_unreadable", "path": str(manifest)},
            )
            continue
        if not isinstance(state, dict):
            continue
        installdir, appid, buildid = (state.get(k) for k in ("installdir", "appid", "buildid"))
        if not isinstance(installdir, str) or installdir.casefold() != install_dir.casefold():
            continue
        if not isinstance(appid, str) or not isinstance(buildid, str):
            log.warning(
                "Steam manifest %s lacks appid or buildid",
                manifest,
                extra={"event": "steam_manifest_incomplete", "path": str(manifest)},
            )
            return None
        name = state.get("name")
        return SteamApp(
            appid=appid,
            buildid=buildid,
            name=name if isinstance(name, str) else None,
            manifest=manifest.name,
        )
    return None


def engine_evidence(exe_path: str | Path) -> list[str]:
    """Unity player files found next to the exe: ``UnityPlayer.dll`` and ``<stem>_Data/``."""
    exe = Path(exe_path)
    found: list[str] = []
    try:
        if (exe.parent / "UnityPlayer.dll").is_file():
            found.append("UnityPlayer.dll")
        data_dir = exe.parent / f"{exe.stem}_Data"
        if data_dir.is_dir():
            found.append(f"{data_dir.name}/")
    except OSError:
        pass
    return found


def detect_engine(exe_path: str | Path) -> tuple[str, list[str]]:
    """``("unity", evidence)`` when both Unity player files are present, else ``"unknown"``."""
    evidence = engine_evidence(exe_path)
    return ("unity" if len(evidence) == 2 else "unknown"), evidence
