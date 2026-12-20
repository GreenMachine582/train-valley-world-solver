"""Typed data contracts for the capture layer.

All coordinates are physical screen pixels in the virtual-desktop space: the process is made
per-monitor DPI-aware before any window is queried (see ``win32.make_process_dpi_aware``).
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from pathlib import Path

BASELINE_DPI = 96
"""Windows' 100% scaling DPI; ``dpi / BASELINE_DPI`` is the display scale factor."""


@dataclass(frozen=True)
class Rect:
    """A screen rectangle; ``right`` and ``bottom`` are exclusive."""

    left: int
    top: int
    right: int
    bottom: int

    @property
    def width(self) -> int:
        return self.right - self.left

    @property
    def height(self) -> int:
        return self.bottom - self.top

    @property
    def is_empty(self) -> bool:
        return self.width <= 0 or self.height <= 0

    def to_dict(self) -> dict[str, int]:
        return {
            "left": self.left,
            "top": self.top,
            "right": self.right,
            "bottom": self.bottom,
            "width": self.width,
            "height": self.height,
        }


@dataclass(frozen=True)
class WindowGeometry:
    """Where a window is on screen.

    ``rect`` is the visible frame (DWM extended frame bounds, falling back to ``GetWindowRect``);
    ``client_rect`` is the client area in screen coordinates, when it could be read.
    """

    rect: Rect
    client_rect: Rect | None
    dpi: int | None

    @property
    def scale(self) -> float | None:
        return None if self.dpi is None else self.dpi / BASELINE_DPI

    def to_dict(self) -> dict[str, object]:
        return {
            "rect": self.rect.to_dict(),
            "client_rect": None if self.client_rect is None else self.client_rect.to_dict(),
            "dpi": self.dpi,
            "scale": self.scale,
        }


@dataclass(frozen=True)
class RawWindow:
    """One top-level window as the platform layer reports it, before any filtering."""

    hwnd: int
    title: str
    pid: int
    visible: bool
    cloaked: bool
    minimised: bool
    rect: Rect | None
    client_rect: Rect | None
    dpi: int | None


@dataclass(frozen=True)
class WindowInfo:
    """A window chosen for capture."""

    hwnd: int
    title: str
    pid: int
    geometry: WindowGeometry
    minimised: bool
    foreground: bool

    def to_dict(self) -> dict[str, object]:
        return {
            "hwnd": self.hwnd,
            "title": self.title,
            "pid": self.pid,
            "minimised": self.minimised,
            "foreground": self.foreground,
            "geometry": self.geometry.to_dict(),
        }


@dataclass(frozen=True)
class MonitorInfo:
    """One display monitor."""

    rect: Rect
    dpi: int | None
    primary: bool

    def to_dict(self) -> dict[str, object]:
        return {
            "rect": self.rect.to_dict(),
            "dpi": self.dpi,
            "scale": None if self.dpi is None else self.dpi / BASELINE_DPI,
            "primary": self.primary,
        }


@dataclass(frozen=True)
class RgbImage:
    """A packed 8-bit RGB image, row-major, top row first."""

    width: int
    height: int
    pixels: bytes = field(repr=False)

    def __post_init__(self) -> None:
        if self.width <= 0 or self.height <= 0:
            raise ValueError(f"image size must be positive, got {self.width}x{self.height}")
        expected = self.width * self.height * 3
        if len(self.pixels) != expected:
            raise ValueError(f"expected {expected} bytes of RGB data, got {len(self.pixels)}")

    @property
    def is_uniform(self) -> bool:
        """True when every pixel has the same colour (e.g. an all-black grab)."""
        first = self.pixels[:3]
        return self.pixels == first * (self.width * self.height)

    def content_hash(self) -> str:
        digest = hashlib.sha256(f"{self.width}x{self.height}:".encode())
        digest.update(self.pixels)
        return f"sha256:{digest.hexdigest()}"


class CaptureRegion(StrEnum):
    """Which part of the window to capture."""

    CLIENT = "client"
    WINDOW = "window"


@dataclass(frozen=True)
class Frame:
    """One captured image of a window, with when and where it was taken."""

    captured_at: datetime
    geometry: WindowGeometry
    region: CaptureRegion
    region_rect: Rect
    content_hash: str
    image: RgbImage | None = field(default=None, repr=False)
    path: Path | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "captured_at": self.captured_at.isoformat(),
            "region": self.region.value,
            "region_rect": self.region_rect.to_dict(),
            "geometry": self.geometry.to_dict(),
            "content_hash": self.content_hash,
            "path": None if self.path is None else self.path.name,
        }
