"""Fakes for the capture layer's two seams: the window system and the grabber."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from tvw_solver.capture.hotkeys import Hotkey, HotkeyRegistrationError
from tvw_solver.capture.models import MonitorInfo, RawWindow, Rect, RgbImage

OWN_PID = 1
GAME_PID = 4242
FRAME_RECT = Rect(100, 100, 900, 700)
CLIENT_RECT = Rect(108, 131, 892, 692)


def raw_window(
    title: str = "Game Window",
    *,
    hwnd: int = 100,
    pid: int = GAME_PID,
    visible: bool = True,
    cloaked: bool = False,
    minimised: bool = False,
    rect: Rect | None = FRAME_RECT,
    client_rect: Rect | None = CLIENT_RECT,
    dpi: int | None = 96,
) -> RawWindow:
    return RawWindow(
        hwnd=hwnd,
        title=title,
        pid=pid,
        visible=visible,
        cloaked=cloaked,
        minimised=minimised,
        rect=rect,
        client_rect=client_rect,
        dpi=dpi,
    )


@dataclass
class FakeWindowSystem:
    windows: list[RawWindow] = field(default_factory=lambda: [raw_window()])
    foreground: int | None = GAME_PID
    exe_paths: dict[int, str] = field(default_factory=dict)
    versions: dict[str, str] = field(default_factory=dict)
    strings: dict[str, dict[str, str]] = field(default_factory=dict)
    processes: dict[int, str] = field(default_factory=dict)
    """pid -> exe file name, for ``find_process_ids``."""
    monitor_list: list[MonitorInfo] = field(
        default_factory=lambda: [
            MonitorInfo(rect=Rect(0, 0, 2560, 1440), dpi=144, primary=True),
            MonitorInfo(rect=Rect(-1920, 0, 0, 1080), dpi=96, primary=False),
        ]
    )

    def list_windows(self) -> list[RawWindow]:
        return list(self.windows)

    def foreground_pid(self) -> int | None:
        return self.foreground

    def process_image_path(self, pid: int) -> str | None:
        return self.exe_paths.get(pid)

    def find_process_ids(self, exe_name: str) -> list[int]:
        return [
            pid for pid, name in self.processes.items() if name.casefold() == exe_name.casefold()
        ]

    def file_version(self, path: str) -> str | None:
        return self.versions.get(path)

    def version_strings(self, path: str) -> dict[str, str]:
        return dict(self.strings.get(path, {}))

    def monitors(self) -> list[MonitorInfo]:
        return list(self.monitor_list)

    def dpi_awareness(self) -> str:
        return "per-monitor"

    def os_version(self) -> dict[str, str]:
        return {"platform": "FakeOS-1", "release": "11", "version": "10.0.1", "edition": "Test"}


def gradient(width: int, height: int, seed: int = 0) -> RgbImage:
    """A non-uniform image whose content depends on ``seed``."""
    pixels = bytes((x + y + seed) % 256 for y in range(height) for x in range(width * 3))
    return RgbImage(width=width, height=height, pixels=pixels)


@dataclass
class FakeGrabber:
    """Returns queued images, or a gradient of the requested size."""

    images: list[RgbImage] = field(default_factory=list)
    requests: list[Rect] = field(default_factory=list)

    @property
    def name(self) -> str:
        return "fake 1.0"

    def grab(self, region: Rect) -> RgbImage:
        self.requests.append(region)
        if self.images:
            return self.images.pop(0)
        return gradient(region.width, region.height)


@dataclass
class FakeHotkeySource:
    """Replays scripted presses: a hotkey id, ``None`` (message loop ended) or an exception."""

    presses: list[int | None | BaseException] = field(default_factory=list)
    refuse: dict[str, str] = field(default_factory=dict)
    """str(hotkey) -> reason, to make ``register`` fail for that key."""
    registered: dict[int, Hotkey] = field(default_factory=dict)
    log: list[str] = field(default_factory=list)
    closed: bool = False

    def register(self, hotkey_id: int, hotkey: Hotkey) -> None:
        if str(hotkey) in self.refuse:
            raise HotkeyRegistrationError(hotkey, self.refuse[str(hotkey)])
        self.registered[hotkey_id] = hotkey
        self.log.append(f"register {hotkey_id} {hotkey}")

    def unregister(self, hotkey_id: int) -> None:
        del self.registered[hotkey_id]
        self.log.append(f"unregister {hotkey_id}")

    def wait(self) -> int | None:
        if not self.presses:
            return None
        press = self.presses.pop(0)
        if isinstance(press, BaseException):
            raise press
        return press

    def close(self) -> None:
        self.closed = True


@dataclass
class FakeClock:
    moment: datetime = datetime(2026, 12, 20, 1, 30, 45, 123456, tzinfo=UTC)
    step: timedelta = timedelta(seconds=1)

    def __call__(self) -> datetime:
        current = self.moment
        self.moment += self.step
        return current
