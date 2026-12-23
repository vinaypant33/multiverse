"""One stop signal for the hotkey, voice, the app and Python code."""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Coroutine
from typing import Any, TypeVar

from multiverse.errors import StoppedError

T = TypeVar("T")


class StopController:
    """stop() may be called from any thread and takes effect immediately."""

    def __init__(self) -> None:
        self._stopped = False
        self._reason = ""
        self._guard = threading.Lock()
        self._waiting: set[tuple[asyncio.AbstractEventLoop, asyncio.Event]] = set()

    @property
    def is_stopped(self) -> bool:
        return self._stopped

    def stop(self, reason: str = "") -> None:
        with self._guard:
            if not self._stopped:
                self._reason = reason
            self._stopped = True
            for loop, event in self._waiting:
                loop.call_soon_threadsafe(event.set)

    def resume(self) -> None:
        with self._guard:
            self._stopped = False

    def raise_if_stopped(self) -> None:
        if self._stopped:
            raise StoppedError(self._message())

    def _message(self) -> str:
        return f"Everything is stopped. {self._reason}".strip()

    async def run(self, work: Coroutine[Any, Any, T]) -> T:
        """Run work, but cancel it as soon as stop() is called."""
        event = asyncio.Event()
        entry = (asyncio.get_running_loop(), event)
        with self._guard:
            if self._stopped:
                work.close()
                raise StoppedError(self._message())
            self._waiting.add(entry)
        task = asyncio.create_task(work)
        signal = asyncio.create_task(event.wait())
        try:
            await asyncio.wait({task, signal}, return_when=asyncio.FIRST_COMPLETED)
            if task.done():
                return task.result()
            raise StoppedError(self._message())
        finally:
            with self._guard:
                self._waiting.discard(entry)
            for item in (task, signal):
                item.cancel()
            await asyncio.gather(task, signal, return_exceptions=True)
