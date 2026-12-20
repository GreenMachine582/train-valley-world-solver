"""The two seams of the capture layer: the window system and the screen grabber.

Logic in ``window.py`` and ``environment.py`` talks only to these protocols, so it runs against
fakes on any OS. The real implementations import their platform modules lazily.
"""

from __future__ import annotations

import sys
from typing import Protocol

from tvw_solver.capture.errors import UnsupportedPlatformError
from tvw_solver.capture.models import MonitorInfo, RawWindow, Rect, RgbImage


class WindowSystem(Protocol):
    """Read-only queries about windows, processes and displays."""

    def list_windows(self) -> list[RawWindow]:
        """Every top-level window, in z-order (topmost first)."""
        ...

    def foreground_pid(self) -> int | None:
        """The process owning the foreground window, if any."""
        ...

    def process_image_path(self, pid: int) -> str | None:
        """The executable path of a process, or ``None`` when it can't be read."""
        ...

    def file_version(self, path: str) -> str | None:
        """An executable's file version (``a.b.c.d``), or ``None`` when it has none."""
        ...

    def monitors(self) -> list[MonitorInfo]: ...

    def dpi_awareness(self) -> str:
        """This process's DPI awareness: ``per-monitor``, ``system`` or ``unaware``."""
        ...

    def os_version(self) -> dict[str, str]: ...


class Grabber(Protocol):
    """Copies a screen region into an RGB image."""

    @property
    def name(self) -> str:
        """Backend name and version, recorded in each sidecar."""
        ...

    def grab(self, region: Rect) -> RgbImage: ...


class MssGrabber:
    """Screen grabs through ``mss`` (chosen in ADR-004)."""

    @property
    def name(self) -> str:
        import mss

        return f"mss {mss.__version__}"

    def grab(self, region: Rect) -> RgbImage:
        import mss

        monitor = {
            "left": region.left,
            "top": region.top,
            "width": region.width,
            "height": region.height,
        }
        with mss.MSS() as sct:
            shot = sct.grab(monitor)
        width, height = shot.size
        return RgbImage(width=width, height=height, pixels=bytes(shot.rgb))


def default_window_system() -> WindowSystem:
    """The real window system for this OS. Only Windows is supported."""
    if sys.platform != "win32":
        raise UnsupportedPlatformError(f"window capture needs Windows, not {sys.platform}")
    from tvw_solver.capture.win32 import Win32WindowSystem

    return Win32WindowSystem()
