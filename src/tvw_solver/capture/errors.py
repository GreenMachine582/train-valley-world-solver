"""Typed capture failures. Each one means: do not save or act on this frame."""

from __future__ import annotations


class CaptureError(Exception):
    """Base class for every capture failure."""


class UnsupportedPlatformError(CaptureError):
    """Window discovery and capture need Windows."""


class WindowNotFoundError(CaptureError):
    """No visible window's title matched."""

    def __init__(self, title_substring: str) -> None:
        super().__init__(f"no visible window title contains {title_substring!r}")
        self.title_substring = title_substring


class AmbiguousWindowError(CaptureError):
    """More than one visible window matched and none matched exactly."""

    def __init__(self, title_substring: str, titles: list[str]) -> None:
        listed = ", ".join(repr(t) for t in titles)
        super().__init__(
            f"{len(titles)} windows match {title_substring!r} ({listed}); use a more specific title"
        )
        self.title_substring = title_substring
        self.titles = titles


class WindowMinimisedError(CaptureError):
    """The window is minimised, so there is nothing on screen to capture."""


class WindowZeroSizeError(CaptureError):
    """The capture region has no area."""


class WindowNotForegroundError(CaptureError):
    """The window is not in the foreground, so other windows may cover it.

    A screen-region grab captures whatever is on top at those pixels, not the window itself.
    """


class BlankFrameError(CaptureError):
    """Every pixel of the grab is one colour: a covered, locked or not-yet-drawn screen."""


class StaleFrameError(CaptureError):
    """The grab is identical to the previous capture of this session."""

    def __init__(self, content_hash: str) -> None:
        super().__init__(f"frame is identical to the previous capture ({content_hash})")
        self.content_hash = content_hash


class GrabSizeMismatchError(CaptureError):
    """The grabber returned an image of a different size from the requested region."""
