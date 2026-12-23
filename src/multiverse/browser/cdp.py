"""A small async client for the Chrome DevTools Protocol."""

from __future__ import annotations

import asyncio
import inspect
import itertools
import json
import logging
from collections.abc import Awaitable, Callable
from typing import Any

from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed, WebSocketException

from multiverse.errors import CdpDisconnectedError, CdpError, CdpTimeoutError

logger = logging.getLogger(__name__)

EventHandler = Callable[[dict[str, Any]], Awaitable[None] | None]

_MAX_MESSAGE_BYTES = 256 * 1024 * 1024  # large screenshots arrive as one message


class CdpConnection:
    """One websocket to the browser, shared by all of its tabs.

    Command parameters and event contents are never logged, because they can
    contain page text or passwords.
    """

    def __init__(self, socket: ClientConnection) -> None:
        self._socket = socket
        self._ids = itertools.count(1)
        self._pending: dict[int, tuple[str, asyncio.Future[dict[str, Any]]]] = {}
        self._handlers: dict[tuple[str, str | None], list[EventHandler]] = {}
        self._handler_tasks: set[asyncio.Task[None]] = set()
        self._closed = asyncio.Event()
        self._reader = asyncio.create_task(self._read_loop(), name="cdp-reader")

    @classmethod
    async def connect(cls, url: str, timeout: float = 10.0) -> CdpConnection:
        try:
            socket = await connect(
                url,
                open_timeout=timeout,
                close_timeout=2,
                max_size=_MAX_MESSAGE_BYTES,
                ping_interval=None,
                compression=None,
                proxy=None,  # the browser is on this computer
            )
        except (OSError, TimeoutError, WebSocketException) as error:
            raise CdpDisconnectedError(f"Could not connect to the browser: {error}") from error
        return cls(socket)

    @property
    def is_closed(self) -> bool:
        return self._closed.is_set()

    async def wait_closed(self) -> None:
        await self._closed.wait()

    async def send(
        self,
        method: str,
        params: dict[str, Any] | None = None,
        *,
        session_id: str | None = None,
        timeout: float = 30.0,
    ) -> dict[str, Any]:
        """Send a command and return its result."""
        if self.is_closed:
            raise CdpDisconnectedError("The connection to the browser is closed.")
        message_id = next(self._ids)
        message: dict[str, Any] = {"id": message_id, "method": method, "params": params or {}}
        if session_id is not None:
            message["sessionId"] = session_id
        future: asyncio.Future[dict[str, Any]] = asyncio.get_running_loop().create_future()
        self._pending[message_id] = (method, future)
        try:
            async with asyncio.timeout(timeout):
                await self._socket.send(json.dumps(message))
                return await future
        except TimeoutError as error:
            raise CdpTimeoutError(f"{method} did not answer within {timeout:g} s.") from error
        except ConnectionClosed as error:
            raise CdpDisconnectedError("The browser disconnected.") from error
        finally:
            self._pending.pop(message_id, None)

    def on(
        self, method: str, handler: EventHandler, *, session_id: str | None = None
    ) -> Callable[[], None]:
        """Call handler for each matching event. Returns an unsubscribe function."""
        key = (method, session_id)
        self._handlers.setdefault(key, []).append(handler)

        def unsubscribe() -> None:
            handlers = self._handlers.get(key, [])
            if handler in handlers:
                handlers.remove(handler)
            if not handlers:
                self._handlers.pop(key, None)

        return unsubscribe

    async def close(self) -> None:
        await self._socket.close()
        await asyncio.gather(self._reader, return_exceptions=True)

    async def _read_loop(self) -> None:
        try:
            async for raw in self._socket:
                try:
                    message = json.loads(raw)
                except ValueError:
                    logger.warning("Ignored a malformed message from the browser.")
                    continue
                if not isinstance(message, dict):
                    logger.warning("Ignored an unexpected message from the browser.")
                elif "id" in message:
                    self._resolve(message)
                elif "method" in message:
                    self._dispatch(message)
        except ConnectionClosed:
            pass
        finally:
            self._closed.set()
            for _, future in self._pending.values():
                if not future.done():
                    future.set_exception(CdpDisconnectedError("The browser disconnected."))
            for task in self._handler_tasks:
                task.cancel()

    def _resolve(self, message: dict[str, Any]) -> None:
        entry = self._pending.get(message["id"])
        if entry is None or entry[1].done():
            return  # the caller already timed out
        method, future = entry
        error = message.get("error")
        if error:
            future.set_exception(
                CdpError(method, error.get("code", 0), error.get("message", "unknown error"))
            )
        else:
            future.set_result(message.get("result", {}))

    def _dispatch(self, message: dict[str, Any]) -> None:
        method = message["method"]
        key = (method, message.get("sessionId"))
        for handler in tuple(self._handlers.get(key, ())):
            try:
                outcome = handler(message.get("params", {}))
            except Exception:
                logger.exception("A handler for %s failed.", method)
                continue
            if inspect.isawaitable(outcome):
                task = asyncio.create_task(self._run_handler(method, outcome))
                self._handler_tasks.add(task)
                task.add_done_callback(self._handler_tasks.discard)

    @staticmethod
    async def _run_handler(method: str, outcome: Awaitable[None]) -> None:
        try:
            await outcome
        except Exception:
            logger.exception("A handler for %s failed.", method)
