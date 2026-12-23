"""Stops everything on a global hotkey, or when the user takes the mouse."""

from __future__ import annotations

import ctypes
import logging
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from ctypes import wintypes

from multiverse.errors import VisionError
from multiverse.vision.window import use_real_pixels

logger = logging.getLogger(__name__)

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_HookProc = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
_MOUSE_HOOK = 14
_HOTKEY_MESSAGE, _QUIT, _WATCH, _UNWATCH = 0x0312, 0x0012, 0x8001, 0x8002
_MOUSE_MOVED = 0x0200
_SENT_BY_PROGRAM = 0x01
_NO_REPEAT = 0x4000
_MODIFIERS = {"alt": 1, "ctrl": 2, "control": 2, "shift": 4, "win": 8}
_NAMED_KEYS = {"esc": 0x1B, "escape": 0x1B, "end": 0x23, "pause": 0x13, "space": 0x20}
_PIXELS_THAT_COUNT = 12  # less than this can be a knocked desk


class _MouseEvent(ctypes.Structure):
    _fields_ = [
        ("point", wintypes.POINT), ("data", wintypes.DWORD), ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD), ("extra", ctypes.c_size_t),
    ]


_user32.SetWindowsHookExW.argtypes = [
    ctypes.c_int, _HookProc, wintypes.HINSTANCE, wintypes.DWORD,
]
_user32.SetWindowsHookExW.restype = wintypes.HHOOK
_user32.CallNextHookEx.argtypes = [
    wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM,
]
_user32.CallNextHookEx.restype = ctypes.c_ssize_t
_user32.UnhookWindowsHookEx.argtypes = [wintypes.HHOOK]
_user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
_user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
_user32.PostThreadMessageW.argtypes = [
    wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
]
_kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
_kernel32.GetModuleHandleW.restype = wintypes.HMODULE


def parse_hotkey(text: str) -> tuple[int, int]:
    """Turn "Ctrl+Alt+Q" into the numbers Windows uses."""
    *modifiers, key = [part.strip().lower() for part in text.split("+")]
    if not modifiers or any(name not in _MODIFIERS for name in modifiers):
        raise ValueError(f"'{text}' is not a hotkey. Use for example Ctrl+Alt+Q.")
    if len(key) == 1 and key.isascii() and key.isalnum():
        code = ord(key.upper())
    elif key in _NAMED_KEYS:
        code = _NAMED_KEYS[key]
    elif key.startswith("f") and key[1:].isdigit() and 1 <= int(key[1:]) <= 24:
        code = 0x6F + int(key[1:])
    else:
        raise ValueError(f"'{text}' is not a hotkey. Use for example Ctrl+Alt+Q.")
    flags = 0
    for name in modifiers:
        flags |= _MODIFIERS[name]
    return flags, code


class HandDetector:
    """Tells the user's own mouse use apart from input sent by a program."""

    def __init__(self) -> None:
        self._moved = 0

    def is_user(self, message: int, flags: int, from_cursor: int) -> bool:
        """from_cursor is how far the event moves the pointer, in pixels."""
        if flags & _SENT_BY_PROGRAM:
            return False
        if message != _MOUSE_MOVED:
            return True  # a real click or scroll
        self._moved += from_cursor
        return self._moved >= _PIXELS_THAT_COUNT


class UserGuard:
    def __init__(self, hotkey: str, on_stop: Callable[[str], None]) -> None:
        self._hotkey_text = hotkey
        self._hotkey = parse_hotkey(hotkey)
        self._on_stop = on_stop
        self._thread: threading.Thread | None = None
        self._thread_id = 0
        self._answered = threading.Event()
        self._problem: str | None = None

    def start(self) -> None:
        self._answered.clear()
        self._problem = None
        self._thread = threading.Thread(target=self._run, name="user-guard", daemon=True)
        self._thread.start()
        self._wait_for_answer()

    def stop(self) -> None:
        if self._thread is not None:
            _user32.PostThreadMessageW(self._thread_id, _QUIT, 0, 0)
            self._thread.join(5)
            self._thread = None

    @contextmanager
    def watch_mouse(self) -> Iterator[None]:
        """While active, any real mouse use stops everything."""
        self._ask(_WATCH)
        try:
            yield
        finally:
            self._ask(_UNWATCH)

    def _ask(self, message: int) -> None:
        self._answered.clear()
        if not _user32.PostThreadMessageW(self._thread_id, message, 0, 0):
            raise VisionError("The emergency stop is not running.")
        self._wait_for_answer()

    def _wait_for_answer(self) -> None:
        if not self._answered.wait(5):
            raise VisionError("The emergency stop did not respond.")
        if self._problem:
            raise VisionError(self._problem)

    def _run(self) -> None:
        self._thread_id = _kernel32.GetCurrentThreadId()
        message = wintypes.MSG()
        _user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 0)  # creates the message queue
        use_real_pixels()
        flags, code = self._hotkey
        if not _user32.RegisterHotKey(None, 1, flags | _NO_REPEAT, code):
            self._problem = (
                f"The stop hotkey {self._hotkey_text} is used by another program. Choose another."
            )
            self._answered.set()
            return
        detector = HandDetector()

        @_HookProc
        def on_mouse(status: int, kind: int, address: int) -> int:
            if status == 0:
                event = ctypes.cast(address, ctypes.POINTER(_MouseEvent)).contents
                now = wintypes.POINT()
                _user32.GetCursorPos(ctypes.byref(now))
                distance = abs(event.point.x - now.x) + abs(event.point.y - now.y)
                if detector.is_user(kind, event.flags, distance):
                    self._on_stop("You used the mouse.")
            return _user32.CallNextHookEx(None, status, kind, address)

        hook = None
        self._answered.set()
        try:
            while _user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
                if message.message == _HOTKEY_MESSAGE:
                    logger.info("The stop hotkey was pressed.")
                    self._on_stop("You pressed the stop hotkey.")
                elif message.message == _WATCH:
                    detector = HandDetector()
                    hook = _user32.SetWindowsHookExW(
                        _MOUSE_HOOK, on_mouse, _kernel32.GetModuleHandleW(None), 0
                    )
                    self._problem = None if hook else "Mouse use cannot be detected."
                    self._answered.set()
                elif message.message == _UNWATCH:
                    if hook:
                        _user32.UnhookWindowsHookEx(hook)
                    hook = None
                    self._answered.set()
        finally:
            if hook:
                _user32.UnhookWindowsHookEx(hook)
            _user32.UnregisterHotKey(None, 1)
