"""Smoke test of the real Win32 layer. Windows only; read-only (no input, no grabs)."""

from __future__ import annotations

import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="needs Windows")


def test_lists_real_visible_windows_and_monitors() -> None:
    from tvw_solver.capture.win32 import Win32WindowSystem

    system = Win32WindowSystem()
    assert system.dpi_awareness() == "per-monitor"
    windows = system.list_windows()
    visible = [w for w in windows if w.visible and not w.cloaked and w.title and w.rect]
    assert visible, "expected at least one visible, titled window on this desktop"
    assert any(w.rect is not None and not w.rect.is_empty for w in visible)
    monitors = system.monitors()
    assert sum(m.primary for m in monitors) == 1
    assert all(m.dpi is not None and m.dpi > 0 for m in monitors)


def test_find_window_finds_a_real_window() -> None:
    from tvw_solver.capture import find_window
    from tvw_solver.capture.win32 import Win32WindowSystem

    system = Win32WindowSystem()
    target = next(
        w
        for w in system.list_windows()
        if w.visible and not w.cloaked and w.title and not w.minimised and w.rect
    )
    info = find_window(target.title, system, own_pid=-1)
    assert info is not None
    assert info.title.casefold() == target.title.casefold()
    assert info.geometry.dpi is not None


def test_reads_own_interpreter_version_strings_and_finds_own_process() -> None:
    import os
    from pathlib import Path

    from tvw_solver.capture.win32 import Win32WindowSystem

    system = Win32WindowSystem()
    exe = system.process_image_path(os.getpid())
    assert exe is not None
    assert os.getpid() in system.find_process_ids(Path(exe).name)
    strings = system.version_strings(exe)
    fixed = system.file_version(exe)
    if fixed is not None:  # python.exe carries a version resource on python.org builds
        assert strings.get("FileVersion")


def test_registers_and_unregisters_an_unusual_hotkey(caplog: pytest.LogCaptureFixture) -> None:
    """Registers ctrl+alt+shift+f24 for a moment and posts WM_QUIT to this thread.

    No key is pressed or simulated, and nothing reaches any other program. Logs at DEBUG so a
    bad ``extra`` key (one that clashes with a LogRecord attribute) fails here.
    """
    import logging

    caplog.set_level(logging.DEBUG)
    from tvw_solver.capture.hotkeys import (
        CAPTURE_ID,
        HotkeyRegistrationError,
        parse_hotkey,
    )
    from tvw_solver.capture.win32_hotkeys import Win32HotkeySource

    source = Win32HotkeySource()
    key = parse_hotkey("ctrl+alt+shift+f24")
    source.register(CAPTURE_ID, key)
    try:
        other = Win32HotkeySource()  # same thread: a second claim on the key must fail
        with pytest.raises(HotkeyRegistrationError, match=r"ctrl\+alt\+shift\+f24"):
            other.register(CAPTURE_ID + 10, key)
        assert source.post_quit()
        assert source.wait() is None
    finally:
        source.unregister(CAPTURE_ID)
        source.close()
    assert any("registered hotkey ctrl+alt+shift+f24" in r.message for r in caplog.records)
