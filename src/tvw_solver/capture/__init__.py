"""Capture: window discovery and screenshot acquisition (docs/architecture.md#capture).

Coordinates are physical screen pixels: the Win32 layer makes the process per-monitor DPI-aware
before it queries any window. Importing this package does not touch any Windows API.
"""

from tvw_solver.capture.backends import (
    Grabber,
    HotkeySource,
    MssGrabber,
    WindowSystem,
    default_hotkey_source,
    default_window_system,
)
from tvw_solver.capture.environment import UNKNOWN, environment_info
from tvw_solver.capture.errors import (
    AmbiguousWindowError,
    BlankFrameError,
    CaptureError,
    GrabSizeMismatchError,
    StaleFrameError,
    UnsupportedPlatformError,
    WindowMinimisedError,
    WindowNotForegroundError,
    WindowNotFoundError,
    WindowZeroSizeError,
)
from tvw_solver.capture.models import (
    CaptureRegion,
    Frame,
    MonitorInfo,
    RawWindow,
    Rect,
    RgbImage,
    WindowGeometry,
    WindowInfo,
)
from tvw_solver.capture.window import CaptureSession, capture_frame, find_window

__all__ = [
    "UNKNOWN",
    "AmbiguousWindowError",
    "BlankFrameError",
    "CaptureError",
    "CaptureRegion",
    "CaptureSession",
    "Frame",
    "GrabSizeMismatchError",
    "Grabber",
    "HotkeySource",
    "MonitorInfo",
    "MssGrabber",
    "RawWindow",
    "Rect",
    "RgbImage",
    "StaleFrameError",
    "UnsupportedPlatformError",
    "WindowGeometry",
    "WindowInfo",
    "WindowMinimisedError",
    "WindowNotForegroundError",
    "WindowNotFoundError",
    "WindowSystem",
    "WindowZeroSizeError",
    "capture_frame",
    "default_hotkey_source",
    "default_window_system",
    "environment_info",
    "find_window",
]
