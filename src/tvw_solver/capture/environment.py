"""The environment facts recorded with every experiment (AGENTS.md rule 6).

The game executable's version resource is recorded as what it is, ``exe_file_version`` and
``exe_product_version``: on the install checked so far those are the Unity player's, not the
game's (``steam.py``). The game version is the user's ``--game-version``, else the Steam build
from the app manifest, else ``"unknown"``; it is never guessed.
"""

from __future__ import annotations

import logging
import os
import sys

import tvw_solver
from tvw_solver.capture.backends import WindowSystem, default_window_system
from tvw_solver.capture.models import BASELINE_DPI, WindowInfo
from tvw_solver.capture.steam import detect_engine, find_steam_app

log = logging.getLogger(__name__)

UNKNOWN = "unknown"

LOCATED_BY_WINDOW = "window"
LOCATED_BY_PROCESS = "process-name"
LOCATED_BY_NONE = "none"


def locate_game_process(
    window: WindowInfo | None,
    system: WindowSystem,
    process_name: str | None = None,
    *,
    own_pid: int | None = None,
) -> tuple[int | None, str]:
    """The game's pid and how it was found: from its window, else by exe name, else neither.

    More than one process with that exe name is ambiguous and gives ``(None, "none")``.
    """
    if window is not None:
        return window.pid, LOCATED_BY_WINDOW
    if not process_name:
        return None, LOCATED_BY_NONE
    own = os.getpid() if own_pid is None else own_pid
    pids = [pid for pid in system.find_process_ids(process_name) if pid != own]
    if len(pids) == 1:
        log.info(
            "game process found by name: %s pid=%s",
            process_name,
            pids[0],
            extra={"event": "process_found", "pid": pids[0], "process_name": process_name},
        )
        return pids[0], LOCATED_BY_PROCESS
    log.warning(
        "%s processes named %r; game process not identified",
        len(pids),
        process_name,
        extra={"event": "process_not_identified", "count": len(pids)},
    )
    return None, LOCATED_BY_NONE


def game_version(user_version: str | None, steam: dict[str, object] | None) -> dict[str, object]:
    """The game version and its source: ``user``, ``steam-appmanifest`` or ``unknown``."""
    if user_version:
        return {"value": user_version, "source": "user"}
    if steam is not None:
        return {
            "value": steam["buildid"],
            "source": "steam-appmanifest",
            "steam_appid": steam["appid"],
        }
    return {"value": UNKNOWN, "source": UNKNOWN}


def exe_info(path: str | None, system: WindowSystem) -> dict[str, object]:
    """The exe's version resource, engine evidence and Steam app, each ``"unknown"`` if unread."""
    if path is None:
        return {
            "exe_path": UNKNOWN,
            "exe_file_version": UNKNOWN,
            "exe_fixed_file_version": UNKNOWN,
            "exe_product_version": UNKNOWN,
            "exe_product_name": UNKNOWN,
            "exe_company_name": UNKNOWN,
            "engine": UNKNOWN,
            "engine_evidence": [],
            "steam": UNKNOWN,
        }
    strings = system.version_strings(path)
    engine, evidence = detect_engine(path)
    steam_app = find_steam_app(path)
    return {
        "exe_path": path,
        # The string, not VS_FIXEDFILEINFO: the fixed info packs each part into 16 bits, and the
        # Unity player's build part (5090843) doesn't fit, so it reads as 44571 there.
        "exe_file_version": strings.get("FileVersion", UNKNOWN),
        "exe_fixed_file_version": system.file_version(path) or UNKNOWN,
        "exe_product_version": strings.get("ProductVersion", UNKNOWN),
        "exe_product_name": strings.get("ProductName", UNKNOWN),
        "exe_company_name": strings.get("CompanyName", UNKNOWN),
        "engine": engine,
        "engine_evidence": evidence,
        "steam": UNKNOWN if steam_app is None else steam_app.to_dict(),
    }


def game_info(
    window: WindowInfo | None,
    system: WindowSystem,
    *,
    process_name: str | None = None,
    user_version: str | None = None,
    own_pid: int | None = None,
) -> dict[str, object]:
    """Where the game process was found, its exe facts, and the game version with its source.

    ``process_name`` is used only when there is no ``window``.
    """
    pid, located_by = locate_game_process(window, system, process_name, own_pid=own_pid)
    path = None if pid is None else system.process_image_path(pid)
    if pid is not None and path is None:
        log.warning(
            "could not read the executable path of pid %s",
            pid,
            extra={"event": "exe_path_unreadable", "pid": pid},
        )
    exe = exe_info(path, system)
    steam = exe["steam"]
    return {
        "located_by": located_by,
        "window_title": UNKNOWN if window is None else window.title,
        "pid": UNKNOWN if pid is None else pid,
        **exe,
        "version": game_version(user_version, steam if isinstance(steam, dict) else None),
    }


def display_info(system: WindowSystem) -> dict[str, object]:
    """Monitor count, the primary monitor's resolution and scaling, and every monitor."""
    monitors = system.monitors()
    primary = next((m for m in monitors if m.primary), None)
    return {
        "monitor_count": len(monitors),
        "primary_resolution": (
            UNKNOWN if primary is None else [primary.rect.width, primary.rect.height]
        ),
        "primary_dpi": UNKNOWN if primary is None or primary.dpi is None else primary.dpi,
        "primary_scale": (
            UNKNOWN if primary is None or primary.dpi is None else primary.dpi / BASELINE_DPI
        ),
        "monitors": [m.to_dict() for m in monitors],
        "dpi_awareness": system.dpi_awareness(),
    }


def environment_info(
    window: WindowInfo | None = None,
    system: WindowSystem | None = None,
    *,
    process_name: str | None = None,
    user_version: str | None = None,
) -> dict[str, object]:
    """Windows version, displays, DPI scaling, the game's exe and version, solver version."""
    system = system or default_window_system()
    return {
        "os": system.os_version(),
        "display": display_info(system),
        "game": game_info(window, system, process_name=process_name, user_version=user_version),
        "python": sys.version.split()[0],
        "solver_version": tvw_solver.__version__,
    }
