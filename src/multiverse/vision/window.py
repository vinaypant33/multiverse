"""Find the browser window on the desktop and take pictures of its page area.

All functions must run in a thread prepared with use_real_pixels(), so that
Windows display scaling cannot shift any coordinate.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import dataclass

import mss
from PIL import Image

from multiverse.errors import VisionError
from multiverse.vision.geometry import Area

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
_PAGE_CLASS = "Chrome_RenderWidgetHostHWND"
_ROOT = 2
_TOPMOST, _NOT_TOPMOST = wintypes.HWND(-1), wintypes.HWND(-2)
_KEEP_PLACE_AND_SHOW = 0x0001 | 0x0002 | 0x0010 | 0x0040
_RESTORE = 9

_user32.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
_user32.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
_user32.EnumWindows.argtypes = [_EnumProc, wintypes.LPARAM]
_user32.EnumChildWindows.argtypes = [wintypes.HWND, _EnumProc, wintypes.LPARAM]
_user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
_user32.IsWindowVisible.argtypes = [wintypes.HWND]
_user32.IsIconic.argtypes = [wintypes.HWND]
_user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
_user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
_user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
_user32.SetWindowPos.argtypes = [
    wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
    wintypes.UINT,
]
_user32.SetForegroundWindow.argtypes = [wintypes.HWND]
_user32.GetForegroundWindow.restype = wintypes.HWND
_user32.WindowFromPoint.argtypes = [wintypes.POINT]
_user32.WindowFromPoint.restype = wintypes.HWND
_user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
_user32.GetAncestor.restype = wintypes.HWND
_user32.GetSystemMetrics.argtypes = [ctypes.c_int]
_user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
_user32.MonitorFromPoint.restype = wintypes.HMONITOR


def use_real_pixels() -> None:
    """Make this thread work in real pixels on every monitor."""
    if not _user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4)):
        raise VisionError("This version of Windows does not support per-monitor scaling.")


def whole_desktop() -> Area:
    return Area(*(_user32.GetSystemMetrics(number) for number in (76, 77, 78, 79)))


def is_on_a_monitor(x: int, y: int) -> bool:
    return bool(_user32.MonitorFromPoint(wintypes.POINT(x, y), 0))


@dataclass(frozen=True)
class PageWindow:
    window: int
    page: int

    def area(self) -> Area:
        box = wintypes.RECT()
        if not _user32.GetWindowRect(self.page, ctypes.byref(box)):
            raise VisionError("The browser window was closed.")
        return Area(box.left, box.top, box.right - box.left, box.bottom - box.top)

    def bring_to_front(self) -> None:
        if _user32.IsIconic(self.window):
            _user32.ShowWindow(self.window, _RESTORE)
        # Windows may refuse to change the active window, but allows raising one.
        for position in (_TOPMOST, _NOT_TOPMOST):
            _user32.SetWindowPos(self.window, position, 0, 0, 0, 0, _KEEP_PLACE_AND_SHOW)
        _user32.SetForegroundWindow(self.window)

    def is_active(self) -> bool:
        return _user32.GetForegroundWindow() == self.window

    def is_on_top_at(self, x: int, y: int) -> bool:
        found = _user32.WindowFromPoint(wintypes.POINT(x, y))
        return bool(found) and _user32.GetAncestor(found, _ROOT) == self.window

    def capture(self) -> Image.Image:
        area = self.area()
        with mss.MSS() as screen:
            shot = screen.grab(
                {"left": area.left, "top": area.top, "width": area.width, "height": area.height}
            )
        return Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")


def _class_name(window: int) -> str:
    buffer = ctypes.create_unicode_buffer(100)
    _user32.GetClassNameW(window, buffer, 100)
    return buffer.value


def restore_minimized(process_id: int) -> None:
    for window in _windows_of(process_id):
        if _user32.IsIconic(window):
            _user32.ShowWindow(window, _RESTORE)


def _windows_of(process_id: int) -> list[int]:
    found: list[int] = []

    def visit(window: int, _: int) -> bool:
        owner = wintypes.DWORD()
        _user32.GetWindowThreadProcessId(window, ctypes.byref(owner))
        if owner.value == process_id and _user32.IsWindowVisible(window):
            found.append(window)
        return True

    _user32.EnumWindows(_EnumProc(visit), 0)
    return found


def find_page_window(process_id: int, width: float, height: float) -> PageWindow | None:
    """Find the window that shows a page of this size, in real pixels."""
    matches: list[PageWindow] = []
    for window in _windows_of(process_id):

        def visit(child: int, _: int, window: int = window) -> bool:
            if _class_name(child) == _PAGE_CLASS and _user32.IsWindowVisible(child):
                candidate = PageWindow(window, child)
                area = candidate.area()
                if abs(area.width - width) <= 2 and abs(area.height - height) <= 2:
                    matches.append(candidate)
            return True

        _user32.EnumChildWindows(window, _EnumProc(visit), 0)
    active = [match for match in matches if match.is_active()]
    if active:
        return active[0]
    if len({match.window for match in matches}) > 1:
        raise VisionError("Several windows of this profile look the same. Close the others.")
    return matches[0] if matches else None
