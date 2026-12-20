"""The Win32 ``WindowSystem``, via ``ctypes`` and the standard library only.

Windows only: import this module lazily (``backends.default_window_system`` does). Every foreign
function gets explicit ``argtypes``/``restype``; without them a 64-bit handle such as
``HWND_TOPMOST`` (-1) is passed as a 32-bit int and the call fails.
"""

from __future__ import annotations

import ctypes
import logging
import platform
from collections.abc import Callable
from ctypes import wintypes
from typing import Any

from tvw_solver.capture.models import MonitorInfo, RawWindow, Rect

log = logging.getLogger(__name__)

_DWMWA_EXTENDED_FRAME_BOUNDS = 9
_DWMWA_CLOAKED = 14
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_MONITORINFOF_PRIMARY = 0x1
_MDT_EFFECTIVE_DPI = 0
_DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
_PROCESS_PER_MONITOR_DPI_AWARE = 2
_ERROR_ACCESS_DENIED = 5
_TH32CS_SNAPPROCESS = 0x2
_INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
_VERSION_STRING_NAMES = (
    "FileVersion",
    "ProductVersion",
    "ProductName",
    "CompanyName",
    "FileDescription",
)
_AWARENESS_NAMES = {0: "unaware", 1: "system", 2: "per-monitor"}

_WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
_MONITORENUMPROC = ctypes.WINFUNCTYPE(
    wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.LPARAM
)


class _MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
    ]


class _PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.c_size_t),  # ULONG_PTR
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", ctypes.c_long),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", wintypes.WCHAR * wintypes.MAX_PATH),
    ]


class _VS_FIXEDFILEINFO(ctypes.Structure):
    _fields_ = [
        (name, wintypes.DWORD)
        for name in (
            "dwSignature",
            "dwStrucVersion",
            "dwFileVersionMS",
            "dwFileVersionLS",
            "dwProductVersionMS",
            "dwProductVersionLS",
            "dwFileFlagsMask",
            "dwFileFlags",
            "dwFileOS",
            "dwFileType",
            "dwFileSubtype",
            "dwFileDateMS",
            "dwFileDateLS",
        )
    ]


def _bind(dll: ctypes.WinDLL, name: str, restype: Any, *argtypes: Any) -> Callable[..., Any]:
    fn = getattr(dll, name)
    fn.restype = restype
    fn.argtypes = list(argtypes)
    return fn  # type: ignore[no-any-return]


class _Api:
    """The foreign functions used here, each bound once with its signature."""

    def __init__(self) -> None:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        dwmapi = ctypes.WinDLL("dwmapi")
        shcore = ctypes.WinDLL("shcore")
        version = ctypes.WinDLL("version")
        hwnd, rect_p = wintypes.HWND, ctypes.POINTER(wintypes.RECT)
        b = wintypes.BOOL
        self.EnumWindows = _bind(user32, "EnumWindows", b, _WNDENUMPROC, wintypes.LPARAM)
        self.GetWindowTextLengthW = _bind(user32, "GetWindowTextLengthW", ctypes.c_int, hwnd)
        self.GetWindowTextW = _bind(
            user32, "GetWindowTextW", ctypes.c_int, hwnd, wintypes.LPWSTR, ctypes.c_int
        )
        self.IsWindowVisible = _bind(user32, "IsWindowVisible", b, hwnd)
        self.IsIconic = _bind(user32, "IsIconic", b, hwnd)
        self.GetWindowRect = _bind(user32, "GetWindowRect", b, hwnd, rect_p)
        self.GetClientRect = _bind(user32, "GetClientRect", b, hwnd, rect_p)
        self.ClientToScreen = _bind(
            user32, "ClientToScreen", b, hwnd, ctypes.POINTER(wintypes.POINT)
        )
        self.GetDpiForWindow = _bind(user32, "GetDpiForWindow", wintypes.UINT, hwnd)
        self.GetWindowThreadProcessId = _bind(
            user32, "GetWindowThreadProcessId", wintypes.DWORD, hwnd, wintypes.LPDWORD
        )
        self.GetForegroundWindow = _bind(user32, "GetForegroundWindow", hwnd)
        self.EnumDisplayMonitors = _bind(
            user32,
            "EnumDisplayMonitors",
            b,
            wintypes.HDC,
            rect_p,
            _MONITORENUMPROC,
            wintypes.LPARAM,
        )
        self.GetMonitorInfoW = _bind(
            user32, "GetMonitorInfoW", b, wintypes.HMONITOR, ctypes.POINTER(_MONITORINFO)
        )
        self.SetProcessDpiAwarenessContext = _bind(
            user32, "SetProcessDpiAwarenessContext", b, ctypes.c_void_p
        )
        self.GetThreadDpiAwarenessContext = _bind(
            user32, "GetThreadDpiAwarenessContext", ctypes.c_void_p
        )
        self.GetAwarenessFromDpiAwarenessContext = _bind(
            user32, "GetAwarenessFromDpiAwarenessContext", ctypes.c_int, ctypes.c_void_p
        )
        self.SetProcessDpiAwareness = _bind(
            shcore, "SetProcessDpiAwareness", ctypes.c_long, ctypes.c_int
        )
        self.GetDpiForMonitor = _bind(
            shcore,
            "GetDpiForMonitor",
            ctypes.c_long,
            wintypes.HMONITOR,
            ctypes.c_int,
            ctypes.POINTER(wintypes.UINT),
            ctypes.POINTER(wintypes.UINT),
        )
        self.DwmGetWindowAttribute = _bind(
            dwmapi,
            "DwmGetWindowAttribute",
            ctypes.c_long,
            hwnd,
            wintypes.DWORD,
            ctypes.c_void_p,
            wintypes.DWORD,
        )
        self.OpenProcess = _bind(
            kernel32, "OpenProcess", wintypes.HANDLE, wintypes.DWORD, b, wintypes.DWORD
        )
        self.CloseHandle = _bind(kernel32, "CloseHandle", b, wintypes.HANDLE)
        self.CreateToolhelp32Snapshot = _bind(
            kernel32, "CreateToolhelp32Snapshot", wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD
        )
        entry_p = ctypes.POINTER(_PROCESSENTRY32W)
        self.Process32FirstW = _bind(kernel32, "Process32FirstW", b, wintypes.HANDLE, entry_p)
        self.Process32NextW = _bind(kernel32, "Process32NextW", b, wintypes.HANDLE, entry_p)
        self.QueryFullProcessImageNameW = _bind(
            kernel32,
            "QueryFullProcessImageNameW",
            b,
            wintypes.HANDLE,
            wintypes.DWORD,
            wintypes.LPWSTR,
            wintypes.PDWORD,
        )
        self.GetFileVersionInfoSizeW = _bind(
            version, "GetFileVersionInfoSizeW", wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPDWORD
        )
        self.GetFileVersionInfoW = _bind(
            version,
            "GetFileVersionInfoW",
            b,
            wintypes.LPCWSTR,
            wintypes.DWORD,
            wintypes.DWORD,
            ctypes.c_void_p,
        )
        self.VerQueryValueW = _bind(
            version,
            "VerQueryValueW",
            b,
            ctypes.c_void_p,
            wintypes.LPCWSTR,
            ctypes.POINTER(ctypes.c_void_p),
            ctypes.POINTER(wintypes.UINT),
        )


def make_process_dpi_aware(api: _Api) -> str:
    """Make this process per-monitor DPI-aware, so Win32 and grab coordinates are physical pixels.

    Without it, Windows virtualises coordinates for a DPI-unaware process on a scaled display,
    and window rectangles would not match the pixels grabbed. It has to happen before any window
    is queried, and the process can set it only once: if something already set it, keep it.
    Returns the awareness that is in effect.
    """
    if not api.SetProcessDpiAwarenessContext(
        ctypes.c_void_p(_DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2)
    ):
        err = ctypes.get_last_error()
        if err != _ERROR_ACCESS_DENIED:  # ACCESS_DENIED: awareness was already set
            api.SetProcessDpiAwareness(_PROCESS_PER_MONITOR_DPI_AWARE)
    awareness = current_dpi_awareness(api)
    if awareness != "per-monitor":
        log.warning(
            "process DPI awareness is %s, not per-monitor: coordinates may be scaled",
            awareness,
            extra={"event": "dpi_awareness", "awareness": awareness},
        )
    return awareness


def current_dpi_awareness(api: _Api) -> str:
    value = int(api.GetAwarenessFromDpiAwarenessContext(api.GetThreadDpiAwarenessContext()))
    return _AWARENESS_NAMES.get(value, f"unknown({value})")


def _rect(r: wintypes.RECT) -> Rect:
    return Rect(r.left, r.top, r.right, r.bottom)


class Win32WindowSystem:
    """``WindowSystem`` backed by user32, dwmapi, shcore, kernel32 and version.dll."""

    def __init__(self) -> None:
        self._api = _Api()
        self._awareness = make_process_dpi_aware(self._api)

    # -- windows -------------------------------------------------------------------------------

    def list_windows(self) -> list[RawWindow]:
        handles: list[int] = []

        def on_window(hwnd: int | None, _lparam: int) -> bool:
            if hwnd:
                handles.append(hwnd)
            return True

        self._api.EnumWindows(_WNDENUMPROC(on_window), 0)
        return [self._describe(h) for h in handles]

    def _describe(self, hwnd: int) -> RawWindow:
        api = self._api
        visible = bool(api.IsWindowVisible(hwnd))
        return RawWindow(
            hwnd=hwnd,
            title=self._title(hwnd),
            pid=self._pid(hwnd),
            visible=visible,
            cloaked=visible and self._cloaked(hwnd),
            minimised=bool(api.IsIconic(hwnd)),
            rect=self._frame_rect(hwnd) if visible else None,
            client_rect=self._client_rect(hwnd) if visible else None,
            dpi=(int(api.GetDpiForWindow(hwnd)) or None) if visible else None,
        )

    def _title(self, hwnd: int) -> str:
        length = int(self._api.GetWindowTextLengthW(hwnd))
        if length <= 0:
            return ""
        buf = ctypes.create_unicode_buffer(length + 1)
        self._api.GetWindowTextW(hwnd, buf, length + 1)
        return buf.value

    def _pid(self, hwnd: int) -> int:
        pid = wintypes.DWORD()
        self._api.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return int(pid.value)

    def _cloaked(self, hwnd: int) -> bool:
        value = wintypes.DWORD()
        hr = self._api.DwmGetWindowAttribute(
            hwnd, _DWMWA_CLOAKED, ctypes.byref(value), ctypes.sizeof(value)
        )
        return hr == 0 and value.value != 0

    def _frame_rect(self, hwnd: int) -> Rect | None:
        r = wintypes.RECT()
        hr = self._api.DwmGetWindowAttribute(
            hwnd, _DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(r), ctypes.sizeof(r)
        )
        if hr == 0:
            return _rect(r)
        if self._api.GetWindowRect(hwnd, ctypes.byref(r)):
            return _rect(r)
        return None

    def _client_rect(self, hwnd: int) -> Rect | None:
        r = wintypes.RECT()
        origin = wintypes.POINT(0, 0)
        if not self._api.GetClientRect(hwnd, ctypes.byref(r)):
            return None
        if not self._api.ClientToScreen(hwnd, ctypes.byref(origin)):
            return None
        return Rect(origin.x, origin.y, origin.x + r.right, origin.y + r.bottom)

    def foreground_pid(self) -> int | None:
        hwnd = self._api.GetForegroundWindow()
        return self._pid(hwnd) if hwnd else None

    # -- processes -----------------------------------------------------------------------------

    def process_image_path(self, pid: int) -> str | None:
        handle = self._api.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return None
        try:
            size = wintypes.DWORD(32768)
            buf = ctypes.create_unicode_buffer(size.value)
            if not self._api.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
                return None
            return buf.value
        finally:
            self._api.CloseHandle(handle)

    def find_process_ids(self, exe_name: str) -> list[int]:
        api = self._api
        snapshot = api.CreateToolhelp32Snapshot(_TH32CS_SNAPPROCESS, 0)
        if not snapshot or snapshot == _INVALID_HANDLE_VALUE:
            log.warning(
                "process snapshot failed (error %s)",
                ctypes.get_last_error(),
                extra={"event": "process_snapshot_failed"},
            )
            return []
        wanted = exe_name.casefold()
        found: list[int] = []
        try:
            entry = _PROCESSENTRY32W()
            entry.dwSize = ctypes.sizeof(_PROCESSENTRY32W)
            ok = api.Process32FirstW(snapshot, ctypes.byref(entry))
            while ok:
                if entry.szExeFile.casefold() == wanted:
                    found.append(int(entry.th32ProcessID))
                ok = api.Process32NextW(snapshot, ctypes.byref(entry))
        finally:
            api.CloseHandle(snapshot)
        return found

    def _version_block(self, path: str) -> ctypes.Array[ctypes.c_char] | None:
        size = int(self._api.GetFileVersionInfoSizeW(path, None))
        if size <= 0:
            return None
        data = ctypes.create_string_buffer(size)
        if not self._api.GetFileVersionInfoW(path, 0, size, data):
            return None
        return data

    def _query(self, data: ctypes.Array[ctypes.c_char], sub_block: str) -> tuple[int, int] | None:
        ptr = ctypes.c_void_p()
        length = wintypes.UINT()
        if not self._api.VerQueryValueW(data, sub_block, ctypes.byref(ptr), ctypes.byref(length)):
            return None
        if not ptr.value:
            return None
        return ptr.value, int(length.value)

    def file_version(self, path: str) -> str | None:
        data = self._version_block(path)
        found = None if data is None else self._query(data, "\\")
        if found is None or found[1] < ctypes.sizeof(_VS_FIXEDFILEINFO):
            return None
        info = _VS_FIXEDFILEINFO.from_address(found[0])
        ms, ls = info.dwFileVersionMS, info.dwFileVersionLS
        return f"{ms >> 16}.{ms & 0xFFFF}.{ls >> 16}.{ls & 0xFFFF}"

    def version_strings(self, path: str) -> dict[str, str]:
        data = self._version_block(path)
        if data is None:
            return {}
        translation = self._query(data, "\\VarFileInfo\\Translation")
        if translation is None or translation[1] < 4:
            return {}
        lang, codepage = (ctypes.c_uint16 * 2).from_address(translation[0])
        prefix = f"\\StringFileInfo\\{lang:04x}{codepage:04x}\\"
        strings: dict[str, str] = {}
        for name in _VERSION_STRING_NAMES:
            found = self._query(data, prefix + name)
            if found is not None:
                # The length counts WCHARs, including the terminating NUL when there is one.
                strings[name] = ctypes.wstring_at(found[0], found[1]).split("\0", 1)[0]
        return strings

    # -- displays ------------------------------------------------------------------------------

    def monitors(self) -> list[MonitorInfo]:
        found: list[MonitorInfo] = []

        def on_monitor(hmon: int, _hdc: int, _rect_p: Any, _lparam: int) -> bool:
            found.append(self._monitor(hmon))
            return True

        self._api.EnumDisplayMonitors(None, None, _MONITORENUMPROC(on_monitor), 0)
        return found

    def _monitor(self, hmon: int) -> MonitorInfo:
        info = _MONITORINFO()
        info.cbSize = ctypes.sizeof(_MONITORINFO)
        self._api.GetMonitorInfoW(hmon, ctypes.byref(info))
        dpi_x, dpi_y = wintypes.UINT(), wintypes.UINT()
        hr = self._api.GetDpiForMonitor(
            hmon, _MDT_EFFECTIVE_DPI, ctypes.byref(dpi_x), ctypes.byref(dpi_y)
        )
        return MonitorInfo(
            rect=_rect(info.rcMonitor),
            dpi=int(dpi_x.value) if hr == 0 else None,
            primary=bool(info.dwFlags & _MONITORINFOF_PRIMARY),
        )

    def dpi_awareness(self) -> str:
        return self._awareness

    def os_version(self) -> dict[str, str]:
        release, version, _csd, _ptype = platform.win32_ver()
        return {
            "platform": platform.platform(),
            "release": release,
            "version": version,
            "edition": platform.win32_edition() or "unknown",
        }
