"""The Win32 ``HotkeySource``: ``RegisterHotKey`` plus a ``GetMessageW`` loop, via ``ctypes``.

Windows only: import lazily (``backends.default_hotkey_source`` does). Hotkeys are registered
with no window, so ``WM_HOTKEY`` arrives in the registering thread's message queue; every method
must run on that thread. Nothing here sends input to any program.

Ctrl+C: ``GetMessageW`` blocks inside a foreign call, where Python can't raise
``KeyboardInterrupt``. A 250 ms thread timer makes it return regularly (``WM_TIMER``, ignored),
so a pending Ctrl+C is raised within a quarter of a second.
"""

from __future__ import annotations

import ctypes
import logging
from collections.abc import Callable
from ctypes import wintypes
from typing import Any

from tvw_solver.capture.hotkeys import Hotkey, HotkeyRegistrationError

log = logging.getLogger(__name__)

WM_HOTKEY = 0x0312
WM_TIMER = 0x0113
WM_QUIT = 0x0012
MOD_NOREPEAT = 0x4000
"""Holding the keys down reports one press, not a stream of auto-repeats."""
ERROR_HOTKEY_ALREADY_REGISTERED = 1409
_TIMER_MS = 250


def _bind(dll: ctypes.WinDLL, name: str, restype: Any, *argtypes: Any) -> Callable[..., Any]:
    fn = getattr(dll, name)
    fn.restype = restype
    fn.argtypes = list(argtypes)
    return fn  # type: ignore[no-any-return]


class _Api:
    def __init__(self) -> None:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        hwnd, uint = wintypes.HWND, wintypes.UINT
        self.RegisterHotKey = _bind(
            user32, "RegisterHotKey", wintypes.BOOL, hwnd, ctypes.c_int, uint, uint
        )
        self.UnregisterHotKey = _bind(user32, "UnregisterHotKey", wintypes.BOOL, hwnd, ctypes.c_int)
        # GetMessageW returns a BOOL that is -1 on error, so read it as a signed int.
        self.GetMessageW = _bind(
            user32, "GetMessageW", ctypes.c_int, ctypes.POINTER(wintypes.MSG), hwnd, uint, uint
        )
        self.SetTimer = _bind(
            user32, "SetTimer", ctypes.c_size_t, hwnd, ctypes.c_size_t, uint, ctypes.c_void_p
        )
        self.KillTimer = _bind(user32, "KillTimer", wintypes.BOOL, hwnd, ctypes.c_size_t)
        self.PostThreadMessageW = _bind(
            user32,
            "PostThreadMessageW",
            wintypes.BOOL,
            wintypes.DWORD,
            uint,
            wintypes.WPARAM,
            wintypes.LPARAM,
        )
        self.GetCurrentThreadId = _bind(kernel32, "GetCurrentThreadId", wintypes.DWORD)


class Win32HotkeySource:
    """Global hotkeys for the thread that creates this object."""

    def __init__(self) -> None:
        self._api = _Api()
        self.thread_id = int(self._api.GetCurrentThreadId())
        self._timer = 0
        self._names: dict[int, str] = {}

    def register(self, hotkey_id: int, hotkey: Hotkey) -> None:
        flags = hotkey.modifier_flags | MOD_NOREPEAT
        if not self._api.RegisterHotKey(None, hotkey_id, flags, hotkey.virtual_key):
            err = ctypes.get_last_error()
            if err == ERROR_HOTKEY_ALREADY_REGISTERED:
                detail = "another program has already registered it; choose another key"
            else:
                detail = f"Windows error {err}: {ctypes.FormatError(err).strip()}"
            raise HotkeyRegistrationError(hotkey, detail)
        self._names[hotkey_id] = str(hotkey)
        log.debug(
            "registered hotkey %s as id %s on thread %s",
            hotkey,
            hotkey_id,
            self.thread_id,
            extra={
                "event": "hotkey_registered",
                "hotkey_id": hotkey_id,
                "thread_id": self.thread_id,
            },
        )

    def unregister(self, hotkey_id: int) -> None:
        name = self._names.pop(hotkey_id, str(hotkey_id))
        if not self._api.UnregisterHotKey(None, hotkey_id):
            raise OSError(f"UnregisterHotKey({name}) failed: error {ctypes.get_last_error()}")
        log.debug("unregistered hotkey %s", name, extra={"event": "hotkey_unregistered"})

    def wait(self) -> int | None:
        if not self._timer:
            self._timer = int(self._api.SetTimer(None, 0, _TIMER_MS, None))
        msg = wintypes.MSG()
        while True:
            result = self._api.GetMessageW(ctypes.byref(msg), None, 0, 0)
            if result == 0:  # WM_QUIT
                return None
            if result == -1:
                raise OSError(f"GetMessageW failed: error {ctypes.get_last_error()}")
            if msg.message == WM_HOTKEY:
                return int(msg.wParam)
            # WM_TIMER and anything else: back to Python (so Ctrl+C can be raised), then wait.

    def close(self) -> None:
        if self._timer:
            self._api.KillTimer(None, self._timer)
            self._timer = 0

    def post_quit(self) -> bool:
        """Ask ``wait`` to return ``None``; callable from another thread."""
        return bool(self._api.PostThreadMessageW(self.thread_id, WM_QUIT, 0, 0))
