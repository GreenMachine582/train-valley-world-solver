from __future__ import annotations

import pytest
from capture_fakes import (
    GAME_PID,
    OWN_PID,
    FakeClock,
    FakeGrabber,
    FakeWindowSystem,
    gradient,
    raw_window,
)

from tvw_solver.capture import (
    AmbiguousWindowError,
    BlankFrameError,
    CaptureRegion,
    CaptureSession,
    GrabSizeMismatchError,
    RawWindow,
    Rect,
    RgbImage,
    StaleFrameError,
    WindowInfo,
    WindowMinimisedError,
    WindowNotForegroundError,
    WindowZeroSizeError,
    capture_frame,
    find_window,
)


def _find(system: FakeWindowSystem, title: str = "Game") -> WindowInfo | None:
    return find_window(title, system, own_pid=OWN_PID)


def _window(raw: RawWindow | None = None) -> WindowInfo:
    info = _find(FakeWindowSystem(windows=[raw or raw_window()]))
    assert info is not None
    return info


class TestFindWindow:
    def test_not_found_returns_none(self) -> None:
        assert _find(FakeWindowSystem(), "Missing") is None

    def test_matches_case_insensitive_substring(self) -> None:
        info = _find(FakeWindowSystem(), "game win")
        assert info is not None
        assert info.title == "Game Window"
        assert info.pid == GAME_PID
        assert info.geometry.client_rect == Rect(108, 131, 892, 692)
        assert info.geometry.scale == 1.0
        assert info.foreground

    def test_skips_hidden_cloaked_and_own_windows(self) -> None:
        system = FakeWindowSystem(
            windows=[
                raw_window("Game hidden", hwnd=1, visible=False),
                raw_window("Game cloaked", hwnd=2, cloaked=True),
                raw_window("Game (my terminal)", hwnd=3, pid=OWN_PID),
            ]
        )
        assert _find(system) is None

    def test_minimised_cloaked_window_is_found_and_refused_as_minimised(self) -> None:
        # Seen on Windows 11: a minimised game window reported as cloaked, at -32000,-32000.
        offscreen = Rect(-32000, -32000, -31840, -31972)
        raw = raw_window(
            "Game", cloaked=True, minimised=True, rect=offscreen, client_rect=offscreen
        )
        info = _find(FakeWindowSystem(windows=[raw]))
        assert info is not None
        assert info.minimised
        grabber = FakeGrabber()
        with pytest.raises(WindowMinimisedError):
            capture_frame(info, grabber=grabber)
        assert grabber.requests == []

    def test_cloaked_window_not_minimised_still_skipped(self) -> None:
        # E.g. on another virtual desktop: not on this screen, so not a candidate.
        raw = raw_window("Game", cloaked=True, minimised=False)
        assert _find(FakeWindowSystem(windows=[raw])) is None

    def test_ambiguous_matches_raise(self) -> None:
        system = FakeWindowSystem(
            windows=[raw_window("Game one", hwnd=1), raw_window("Game two", hwnd=2)]
        )
        with pytest.raises(AmbiguousWindowError) as exc:
            _find(system)
        assert exc.value.titles == ["Game one", "Game two"]

    def test_single_exact_match_wins_over_substrings(self) -> None:
        system = FakeWindowSystem(
            windows=[raw_window("Game - editor", hwnd=1), raw_window("game", hwnd=2)]
        )
        info = _find(system, "Game")
        assert info is not None
        assert info.hwnd == 2

    def test_not_foreground_when_other_process_has_focus(self) -> None:
        info = _find(FakeWindowSystem(foreground=999))
        assert info is not None
        assert not info.foreground

    def test_empty_title_rejected(self) -> None:
        with pytest.raises(ValueError, match="empty"):
            _find(FakeWindowSystem(), "  ")

    def test_missing_rect_becomes_empty(self) -> None:
        info = _window(raw_window(rect=None, client_rect=None))
        assert info.geometry.rect.is_empty


class TestCaptureFrame:
    def test_captures_client_area_by_default(self) -> None:
        grabber = FakeGrabber()
        clock = FakeClock()
        frame = capture_frame(_window(), grabber=grabber, clock=clock)
        assert grabber.requests == [Rect(108, 131, 892, 692)]
        assert frame.region is CaptureRegion.CLIENT
        assert frame.image is not None
        assert (frame.image.width, frame.image.height) == (784, 561)
        assert frame.content_hash.startswith("sha256:")
        assert frame.captured_at.tzinfo is not None

    def test_window_region_uses_frame_rect(self) -> None:
        grabber = FakeGrabber()
        capture_frame(_window(), grabber=grabber, region=CaptureRegion.WINDOW)
        assert grabber.requests == [Rect(100, 100, 900, 700)]

    def test_client_falls_back_to_frame_when_unknown(self) -> None:
        grabber = FakeGrabber()
        capture_frame(_window(raw_window(client_rect=None)), grabber=grabber)
        assert grabber.requests == [Rect(100, 100, 900, 700)]

    def test_minimised_raises_without_grabbing(self) -> None:
        grabber = FakeGrabber()
        with pytest.raises(WindowMinimisedError):
            capture_frame(_window(raw_window(minimised=True)), grabber=grabber)
        assert grabber.requests == []

    @pytest.mark.parametrize("rect", [Rect(10, 10, 10, 50), Rect(10, 10, 50, 10), Rect(5, 5, 0, 0)])
    def test_zero_size_raises(self, rect: Rect) -> None:
        grabber = FakeGrabber()
        with pytest.raises(WindowZeroSizeError):
            capture_frame(_window(raw_window(client_rect=rect)), grabber=grabber)
        assert grabber.requests == []

    def test_background_window_refused_by_default(self) -> None:
        info = _find(FakeWindowSystem(foreground=None))
        assert info is not None
        with pytest.raises(WindowNotForegroundError):
            capture_frame(info, grabber=FakeGrabber())

    def test_background_window_allowed_when_asked(self) -> None:
        info = _find(FakeWindowSystem(foreground=None))
        assert info is not None
        frame = capture_frame(info, grabber=FakeGrabber(), require_foreground=False)
        assert frame.image is not None

    def test_uniform_frame_is_blank(self) -> None:
        black = RgbImage(width=784, height=561, pixels=bytes(784 * 561 * 3))
        with pytest.raises(BlankFrameError):
            capture_frame(_window(), grabber=FakeGrabber(images=[black]))

    def test_size_mismatch_raises(self) -> None:
        with pytest.raises(GrabSizeMismatchError):
            capture_frame(_window(), grabber=FakeGrabber(images=[gradient(10, 10)]))

    def test_identical_second_frame_is_stale(self) -> None:
        session = CaptureSession()
        window = _window()
        grabber = FakeGrabber()
        first = capture_frame(window, grabber=grabber, session=session)
        with pytest.raises(StaleFrameError) as exc:
            capture_frame(window, grabber=grabber, session=session)
        assert exc.value.content_hash == first.content_hash

    def test_changed_frame_is_not_stale(self) -> None:
        session = CaptureSession()
        window = _window()
        grabber = FakeGrabber(images=[gradient(784, 561, 0), gradient(784, 561, 1)])
        a = capture_frame(window, grabber=grabber, session=session)
        b = capture_frame(window, grabber=grabber, session=session)
        assert a.content_hash != b.content_hash
        assert session.last_hash == b.content_hash

    def test_session_seeded_with_previous_hash(self) -> None:
        image = gradient(784, 561)
        session = CaptureSession(last_hash=image.content_hash())
        with pytest.raises(StaleFrameError):
            capture_frame(_window(), grabber=FakeGrabber(images=[image]), session=session)
