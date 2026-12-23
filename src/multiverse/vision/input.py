"""Operate the real mouse and keyboard.

Every step checks the stop signal, and a pressed button is always released.
Like window.py, this must run in a thread prepared with use_real_pixels().
"""

from __future__ import annotations

import ctypes
import time
from collections.abc import Callable
from ctypes import wintypes

from multiverse.errors import VisionError
from multiverse.vision.geometry import to_absolute
from multiverse.vision.window import is_on_a_monitor, whole_desktop

Check = Callable[[], None]  # raises if the user wants to stop

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_MOVE, _ABSOLUTE, _WHOLE_DESKTOP = 0x0001, 0x8000, 0x4000
_LEFT, _RIGHT = (0x0002, 0x0004), (0x0008, 0x0010)
_KEY_UP, _UNICODE = 0x0002, 0x0004
_CONTROL, _BACKSPACE = 0x11, 0x08
_MOVE_STEPS = 12


class _MouseInput(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG), ("dy", wintypes.LONG), ("data", wintypes.DWORD),
        ("flags", wintypes.DWORD), ("time", wintypes.DWORD), ("extra", ctypes.c_size_t),
    ]


class _KeyInput(ctypes.Structure):
    _fields_ = [
        ("key", wintypes.WORD), ("scan", wintypes.WORD), ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD), ("extra", ctypes.c_size_t),
    ]


class _Either(ctypes.Union):
    _fields_ = [("mouse", _MouseInput), ("keyboard", _KeyInput)]


class _Input(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("value", _Either)]


_user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(_Input), ctypes.c_int]
_user32.SendInput.restype = wintypes.UINT


def _send(*inputs: _Input) -> None:
    batch = (_Input * len(inputs))(*inputs)
    if _user32.SendInput(len(inputs), batch, ctypes.sizeof(_Input)) != len(inputs):
        raise VisionError("Windows blocked the mouse or keyboard input.")


def _mouse(flags: int, x: int = 0, y: int = 0) -> _Input:
    return _Input(0, _Either(mouse=_MouseInput(x, y, 0, flags, 0, 0)))


def _key(key: int = 0, scan: int = 0, flags: int = 0) -> _Input:
    return _Input(1, _Either(keyboard=_KeyInput(key, scan, flags, 0, 0)))


def position() -> tuple[int, int]:
    point = wintypes.POINT()
    _user32.GetCursorPos(ctypes.byref(point))
    return point.x, point.y


def move_to(x: int, y: int, check: Check) -> None:
    """Move in small steps, so that the user sees it and can interrupt."""
    if not is_on_a_monitor(x, y):
        raise VisionError("The target is outside the screen. Move the browser window fully into view.")
    start_x, start_y = position()
    desktop = whole_desktop()
    for step in range(1, _MOVE_STEPS + 1):
        check()
        part = step / _MOVE_STEPS
        next_x = round(start_x + (x - start_x) * part)
        next_y = round(start_y + (y - start_y) * part)
        absolute = to_absolute(next_x, next_y, desktop)
        _send(_mouse(_MOVE | _ABSOLUTE | _WHOLE_DESKTOP, *absolute))
        time.sleep(0.012)
    check()
    if position() != (x, y):
        raise VisionError("The mouse could not reach the target.")


def click(check: Check) -> None:
    """Click the main button at the current position."""
    # Left-handed users can swap the buttons, which also affects sent input.
    down, up = _RIGHT if _user32.GetSystemMetrics(23) else _LEFT
    check()
    _send(_mouse(down))
    try:
        time.sleep(0.06)
    finally:
        _send(_mouse(up))


def _press(key: int, *, control: bool = False) -> None:
    keys = [_key(key), _key(key, flags=_KEY_UP)]
    if control:
        keys = [_key(_CONTROL), *keys, _key(_CONTROL, flags=_KEY_UP)]
    _send(*keys)
    time.sleep(0.03)


def replace_text(text: str, check: Check) -> None:
    """Replace the text of the field that has the focus, character by character."""
    check()
    _press(ord("A"), control=True)
    _press(_BACKSPACE)
    for character in text:
        check()
        units = character.encode("utf-16-le")
        for start in range(0, len(units), 2):
            code = int.from_bytes(units[start : start + 2], "little")
            _send(_key(scan=code, flags=_UNICODE), _key(scan=code, flags=_UNICODE | _KEY_UP))
        time.sleep(0.008)
