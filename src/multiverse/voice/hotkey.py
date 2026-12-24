"""One global hotkey, for push-to-talk."""

from __future__ import annotations

import ctypes
import threading
from collections.abc import Callable
from ctypes import wintypes

from multiverse.errors import VoiceError
from multiverse.vision.guard import parse_hotkey

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_HOTKEY_MESSAGE, _QUIT, _NO_REPEAT = 0x0312, 0x0012, 0x4000


class Hotkey:
    """Calls on_press from its own thread each time the hotkey is pressed."""

    def __init__(self, text: str, on_press: Callable[[], None]) -> None:
        self._text, self._keys, self._on_press = text, parse_hotkey(text), on_press
        self._thread: threading.Thread | None = None
        self._thread_id = 0
        self._ready = threading.Event()
        self._works = False

    def start(self) -> None:
        self._ready.clear()
        self._thread = threading.Thread(target=self._run, name="push-to-talk", daemon=True)
        self._thread.start()
        if not self._ready.wait(5) or not self._works:
            self._thread = None
            raise VoiceError(f"The hotkey {self._text} is used by another program. Choose another.")

    def stop(self) -> None:
        if self._thread is not None:
            _user32.PostThreadMessageW(self._thread_id, _QUIT, 0, 0)
            self._thread.join(5)
            self._thread = None

    def _run(self) -> None:
        self._thread_id = _kernel32.GetCurrentThreadId()
        message = wintypes.MSG()
        _user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 0)
        flags, code = self._keys
        self._works = bool(_user32.RegisterHotKey(None, 1, flags | _NO_REPEAT, code))
        self._ready.set()
        if not self._works:
            return
        try:
            while _user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
                if message.message == _HOTKEY_MESSAGE:
                    self._on_press()
        finally:
            _user32.UnregisterHotKey(None, 1)
