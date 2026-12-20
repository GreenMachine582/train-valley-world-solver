"""The seams of the capture layer: the window system, the screen grabber and the hotkey source.

Logic in ``window.py``, ``environment.py`` and ``hotkeys.py`` talks only to these protocols, so it
runs against fakes on any OS. The real implementations import their platform modules lazily.
"""

from __future__ import annotations

import sys
from typing import TYPE_CHECKING, Protocol

from tvw_solver.capture.errors import UnsupportedPlatformError
from tvw_solver.capture.models import MonitorInfo, RawWindow, Rect, RgbImage

if TYPE_CHECKING:
    from tvw_solver.capture.hotkeys import Hotkey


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

    def find_process_ids(self, exe_name: str) -> list[int]:
        """Every running process whose executable file name equals ``exe_name`` (any case)."""
        ...

    def file_version(self, path: str) -> str | None:
        """An executable's VS_FIXEDFILEINFO file version (``a.b.c.d``), or ``None``.

        Each part is 16 bits, so a larger build number (Unity's 5090843) is cut: prefer the
        ``FileVersion`` string from ``version_strings``."""
        ...

    def version_strings(self, path: str) -> dict[str, str]:
        """The exe's version-resource strings present (``FileVersion``, ``ProductVersion``,
        ``ProductName``,
        ``CompanyName``, ``FileDescription``) in its first listed language; ``{}`` if none."""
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


class HotkeySource(Protocol):
    """System-wide hotkeys, delivered to the thread that registered them.

    ``register``, ``wait``, ``unregister`` and ``close`` must all be called on one thread.
    """

    def register(self, hotkey_id: int, hotkey: Hotkey) -> None:
        """Claim ``hotkey``; raises ``HotkeyRegistrationError`` if it can't."""
        ...

    def unregister(self, hotkey_id: int) -> None: ...

    def wait(self) -> int | None:
        """Block until a registered hotkey is pressed and return its id; ``None`` when the
        message loop is told to quit. May raise ``KeyboardInterrupt`` on Ctrl+C."""
        ...

    def close(self) -> None:
        """Release anything ``wait`` set up. Safe to call more than once."""
        ...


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


def default_hotkey_source() -> HotkeySource:
    """Win32 global hotkeys on the calling thread. Only Windows is supported."""
    if sys.platform != "win32":
        raise UnsupportedPlatformError(f"global hotkeys need Windows, not {sys.platform}")
    from tvw_solver.capture.win32_hotkeys import Win32HotkeySource

    return Win32HotkeySource()
