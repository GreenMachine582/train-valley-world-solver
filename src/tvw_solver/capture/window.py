"""Window discovery and frame capture, independent of the OS behind the protocols."""

from __future__ import annotations

import logging
import os
from collections.abc import Callable
from datetime import UTC, datetime

from tvw_solver.capture.backends import Grabber, MssGrabber, WindowSystem, default_window_system
from tvw_solver.capture.errors import (
    AmbiguousWindowError,
    BlankFrameError,
    GrabSizeMismatchError,
    StaleFrameError,
    WindowMinimisedError,
    WindowNotForegroundError,
    WindowZeroSizeError,
)
from tvw_solver.capture.models import (
    CaptureRegion,
    Frame,
    RawWindow,
    Rect,
    WindowGeometry,
    WindowInfo,
)

log = logging.getLogger(__name__)

_EMPTY = Rect(0, 0, 0, 0)


class CaptureSession:
    """Remembers the last frame's hash so an unchanged frame is reported as stale."""

    def __init__(self, last_hash: str | None = None) -> None:
        self.last_hash = last_hash

    def check(self, content_hash: str) -> None:
        """Raise ``StaleFrameError`` if ``content_hash`` equals the previous capture's."""
        if content_hash == self.last_hash:
            raise StaleFrameError(content_hash)

    def record(self, content_hash: str) -> None:
        self.last_hash = content_hash


def _is_candidate(raw: RawWindow, needle: str, own_pid: int) -> bool:
    """A visible, titled, matching window of another process that is minimised or uncloaked.

    A minimised window is kept even when DWM reports it as cloaked (observed on Windows 11 for
    a minimised game window, at -32000,-32000), so that capture reports it as minimised rather
    than not found. A cloaked window that isn't minimised (on another virtual desktop, or a
    suspended app's) stays excluded: it isn't on this desktop, and treating it as the game
    could make a wrong window ambiguous with the right one.
    """
    return (
        raw.visible
        and (raw.minimised or not raw.cloaked)
        and raw.pid != own_pid
        and bool(raw.title)
        and needle in raw.title.casefold()
    )


def _pick(matches: list[RawWindow], title_substring: str) -> RawWindow:
    if len(matches) == 1:
        return matches[0]
    needle = title_substring.casefold()
    exact = [m for m in matches if m.title.casefold() == needle]
    if len(exact) == 1:
        return exact[0]
    raise AmbiguousWindowError(title_substring, [m.title for m in matches])


def _to_info(raw: RawWindow, foreground_pid: int | None) -> WindowInfo:
    geometry = WindowGeometry(rect=raw.rect or _EMPTY, client_rect=raw.client_rect, dpi=raw.dpi)
    return WindowInfo(
        hwnd=raw.hwnd,
        title=raw.title,
        pid=raw.pid,
        geometry=geometry,
        minimised=raw.minimised,
        foreground=foreground_pid is not None and foreground_pid == raw.pid,
    )


def find_window(
    title_substring: str,
    system: WindowSystem | None = None,
    *,
    own_pid: int | None = None,
) -> WindowInfo | None:
    """Find the one visible window whose title contains ``title_substring`` (case-insensitive).

    This process's own windows are skipped, and so are cloaked windows unless minimised
    (``_is_candidate``). A minimised match is returned; ``capture_frame`` then refuses it with
    ``WindowMinimisedError``. When several windows match,
    a single exact (case-insensitive) title match wins; otherwise ``AmbiguousWindowError`` is
    raised rather than guessing. Returns ``None`` when nothing matches.
    """
    if not title_substring.strip():
        raise ValueError("window title must not be empty")
    system = system or default_window_system()
    own = os.getpid() if own_pid is None else own_pid
    needle = title_substring.casefold()
    matches = [w for w in system.list_windows() if _is_candidate(w, needle, own)]
    if not matches:
        log.info("window not found", extra={"event": "window_not_found", "title": title_substring})
        return None
    info = _to_info(_pick(matches, title_substring), system.foreground_pid())
    log.info(
        "window found: hwnd=%s title=%r pid=%s foreground=%s",
        info.hwnd,
        info.title,
        info.pid,
        info.foreground,
        extra={"event": "window_found", "hwnd": info.hwnd, "pid": info.pid},
    )
    return info


def region_rect(window: WindowInfo, region: CaptureRegion) -> Rect:
    """The screen rectangle to grab; the client area falls back to the frame when unknown."""
    if region is CaptureRegion.CLIENT and window.geometry.client_rect is not None:
        return window.geometry.client_rect
    return window.geometry.rect


def _check_capturable(window: WindowInfo, rect: Rect, require_foreground: bool) -> None:
    if window.minimised:
        raise WindowMinimisedError(f"window {window.title!r} is minimised")
    if rect.is_empty:
        raise WindowZeroSizeError(
            f"window {window.title!r} capture region is {rect.width}x{rect.height}"
        )
    if require_foreground and not window.foreground:
        raise WindowNotForegroundError(
            f"window {window.title!r} is not in the foreground; bring it to the front "
            "(with 'capture', use --delay) so no other window covers it"
        )


def capture_frame(
    window: WindowInfo,
    *,
    grabber: Grabber | None = None,
    session: CaptureSession | None = None,
    region: CaptureRegion = CaptureRegion.CLIENT,
    require_foreground: bool = True,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> Frame:
    """Grab one frame of ``window``, refusing anything that would be a bad frame.

    Raises a ``CaptureError`` subclass when the window is minimised, has no area, is not in the
    foreground (unless ``require_foreground`` is false), the grab is one flat colour, the grab
    has the wrong size, or it is identical to the session's previous frame.
    """
    rect = region_rect(window, region)
    _check_capturable(window, rect, require_foreground)
    grabber = grabber or MssGrabber()
    captured_at = clock()
    image = grabber.grab(rect)
    if (image.width, image.height) != (rect.width, rect.height):
        raise GrabSizeMismatchError(
            f"asked for {rect.width}x{rect.height}, got {image.width}x{image.height}"
        )
    if image.is_uniform:
        raise BlankFrameError(f"every pixel of the {rect.width}x{rect.height} grab is one colour")
    content_hash = image.content_hash()
    if session is not None:
        session.check(content_hash)
        session.record(content_hash)
    log.info(
        "frame captured: %sx%s %s",
        image.width,
        image.height,
        content_hash,
        extra={"event": "frame_captured", "hwnd": window.hwnd, "hash": content_hash},
    )
    return Frame(
        captured_at=captured_at,
        geometry=window.geometry,
        region=region,
        region_rect=rect,
        content_hash=content_hash,
        image=image,
    )
