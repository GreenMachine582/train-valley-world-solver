"""The environment facts recorded with every experiment (AGENTS.md rule 6).

The game version is read from the game executable's file version. When the window or its
process path can't be read it is ``"unknown"``: it is never guessed.
"""

from __future__ import annotations

import logging
import sys

import tvw_solver
from tvw_solver.capture.backends import WindowSystem, default_window_system
from tvw_solver.capture.models import BASELINE_DPI, WindowInfo

log = logging.getLogger(__name__)

UNKNOWN = "unknown"


def game_info(window: WindowInfo | None, system: WindowSystem) -> dict[str, object]:
    """The game window's title, executable path and file version, each ``"unknown"`` if unread."""
    if window is None:
        return {"window_title": UNKNOWN, "exe_path": UNKNOWN, "file_version": UNKNOWN}
    path = system.process_image_path(window.pid)
    version = system.file_version(path) if path else None
    if path is None:
        log.warning(
            "could not read the executable path of pid %s",
            window.pid,
            extra={"event": "exe_path_unreadable", "pid": window.pid},
        )
    return {
        "window_title": window.title,
        "exe_path": path or UNKNOWN,
        "file_version": version or UNKNOWN,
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
    window: WindowInfo | None = None, system: WindowSystem | None = None
) -> dict[str, object]:
    """Windows version, displays, DPI scaling, game executable and solver version."""
    system = system or default_window_system()
    return {
        "os": system.os_version(),
        "display": display_info(system),
        "game": game_info(window, system),
        "python": sys.version.split()[0],
        "solver_version": tvw_solver.__version__,
    }
