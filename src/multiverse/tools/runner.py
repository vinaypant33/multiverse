"""The only way to run a tool: validate, ask for approval, act, report."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from types import TracebackType
from typing import Any

from pydantic import ValidationError

from multiverse.browser.session import BrowserSession
from multiverse.config import data_dir
from multiverse.errors import (
    CdpDisconnectedError,
    CdpTimeoutError,
    FrameGoneError,
    MultiverseError,
    NavigationError,
    StoppedError,
    ToolError,
    VisionError,
)
from multiverse.safety import Approver, SafetyGate, StopController
from multiverse.tools.base import ToolFailure, ToolResult
from multiverse.tools.context import ToolContext
from multiverse.tools.registry import TOOLS
from multiverse.vision.fallback import VisionFallback
from multiverse.vision.settings import VisionSettings

logger = logging.getLogger(__name__)

_ERROR_CODES: tuple[tuple[type[MultiverseError], str], ...] = (
    (StoppedError, "stopped"),
    (CdpDisconnectedError, "disconnected"),
    (CdpTimeoutError, "timeout"),
    (NavigationError, "navigation_failed"),
    (FrameGoneError, "page_changed"),
    (VisionError, "vision_unavailable"),
)


class Toolbox:
    """Runs tools in one browser, one at a time.

    approver is asked before anything is sent, submitted, bought or deleted.
    Without one, those actions are refused.

    vision turns on Method 2: if a normal action does not work, the real mouse
    is used. It needs "async with", which also starts the stop hotkey.
    """

    def __init__(
        self,
        session: BrowserSession,
        *,
        approver: Approver | None = None,
        stop: StopController | None = None,
        screenshots: Path | None = None,
        vision: VisionSettings | VisionFallback | None = None,
        fallback_log: Path | None = None,
    ) -> None:
        self.stop = stop or StopController()
        if isinstance(vision, VisionSettings):
            log_file = fallback_log or data_dir() / "logs" / "fallbacks.jsonl"
            vision = VisionFallback(vision, self.stop, log_file)
        self._vision = vision
        self._context = ToolContext(
            session, SafetyGate(approver), screenshots or data_dir() / "screenshots", vision
        )
        self._one_at_a_time = asyncio.Lock()

    @property
    def has_vision(self) -> bool:
        return self._vision is not None

    @property
    def waited_for_user(self) -> float:
        """Seconds spent on approval questions, which are not the agent's time."""
        return self._context.gate.waited

    @staticmethod
    def schemas() -> list[dict[str, Any]]:
        """All tools in the format used for language model tool calls."""
        return [tool.schema() for tool in TOOLS.values()]

    async def run(self, name: str, arguments: Mapping[str, Any] | None = None) -> ToolResult:
        """Run one tool. Problems are returned in the result, not raised."""
        started = time.perf_counter()

        def failed(code: str, message: str, method: str = "none") -> ToolResult:
            duration = round(time.perf_counter() - started, 3)
            return ToolResult(False, method, None, ToolFailure(code, message), duration)

        tool = TOOLS.get(name)
        if tool is None:
            return failed("unknown_tool", f"There is no tool named '{name[:50]}'.")
        try:
            values = tool.arguments.model_validate(dict(arguments or {}))
        except ValidationError as error:
            # The rejected value itself is left out, as it may be private.
            problems = "; ".join(
                f"{'.'.join(map(str, item['loc'])) or 'arguments'}: {item['msg']}"
                for item in error.errors(include_input=False, include_url=False)
            )
            return failed("invalid_arguments", problems)

        method = "none"

        async def work() -> dict[str, Any]:
            nonlocal method
            approved = False
            if tool.check is not None:
                request = await tool.check(self._context, values)
                if request is not None:
                    await self._context.gate.require(request)
                    approved = True
            method = "cdp"
            try:
                return await tool.run(self._context, values)
            except ToolError as error:
                if self._vision is None or error.code not in tool.fallback_codes:
                    raise
                method = "vision"
                return await tool.fallback(self._context, values, error, approved)

        async with self._one_at_a_time:
            try:
                result = await self.stop.run(work())
            except ToolError as error:
                return failed(error.code, str(error), method)
            except MultiverseError as error:
                code = next((c for kind, c in _ERROR_CODES if isinstance(error, kind)), "browser")
                return failed(code, str(error), method)
            except Exception:
                logger.exception("The tool %s failed unexpectedly.", name)
                return failed("internal", "The tool failed unexpectedly.", method)
        return ToolResult(True, method, result, None, round(time.perf_counter() - started, 3))

    async def watch_user(self, on_action: Callable[[dict[str, Any]], None]) -> None:
        """Report what the user does on the current page. Harmless to call again."""
        async with self._one_at_a_time:
            try:
                page = await self._context.page()
                await page.watch_user(on_action)
            except MultiverseError:
                logger.debug("The page is changing, so it is watched a little later.")

    async def close(self) -> None:
        self._context.close()
        if self._vision is not None:
            await self._vision.close()

    async def __aenter__(self) -> Toolbox:
        if self._vision is not None:
            self._vision.start()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self.close()
