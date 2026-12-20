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
