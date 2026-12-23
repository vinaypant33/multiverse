"""Method 2: look at the screen, use the real mouse, and check the result."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, TypeVar

from PIL import Image

from multiverse.errors import FrameGoneError, ToolError, VisionError
from multiverse.safety import ApprovalRequest, StopController
from multiverse.safety.gate import is_risky_text, reason_to_ask_before_click
from multiverse.vision import input as real_input
from multiverse.vision import window as desktop
from multiverse.vision.client import Located, VisionClient
from multiverse.vision.geometry import GRID, around, black_out, changed_pixels
from multiverse.vision.guard import UserGuard
from multiverse.vision.settings import VisionSettings
from multiverse.vision.window import PageWindow

if TYPE_CHECKING:
    from multiverse.browser.page import Page
    from multiverse.tools.context import ElementRef, ToolContext

logger = logging.getLogger(__name__)
T = TypeVar("T")

MAX_ATTEMPTS = 3
_CLEAR_CHANGE = 40  # pixels; a blinking text cursor is smaller
_SAME_PLACE = 200  # pixels around the target that may differ after an approval
_CAPTCHA = re.compile(r"captcha|not a robot|are (?:you )?human|रोबोट", re.IGNORECASE)
_ASK_USER = "Please do this step yourself, or describe the target differently."


@dataclass
class View:
    window: PageWindow
    image: Image.Image
    scale: float  # real pixels per page unit


@dataclass
class _Report:
    """Why the fallback was needed and how it went."""

    tool: str
    reason: str
    attempts: list[str] = field(default_factory=list)


class VisionFallback:
    def __init__(
        self,
        settings: VisionSettings,
        stop: StopController,
        log_file: Path,
        client: VisionClient | None = None,
    ) -> None:
        self._client = client or VisionClient(settings)
        self._stop = stop
        self._guard = UserGuard(settings.stop_hotkey, stop.stop)
        self._log_file = log_file
        self._thread = ThreadPoolExecutor(
            1, thread_name_prefix="desktop", initializer=desktop.use_real_pixels
        )

    def start(self) -> None:
        self._guard.start()

    async def close(self) -> None:
        self._guard.stop()
        await self._client.close()
        self._thread.shutdown(wait=True)

    async def _on_desktop(self, work: Callable[[], T]) -> T:
        return await asyncio.get_running_loop().run_in_executor(self._thread, work)

    # Public actions

    async def click(
        self,
        context: ToolContext,
        target: str,
        reason: ToolError,
        *,
        tool: str,
        ref: ElementRef | None = None,
        approved: bool = False,
        expected: str = "",
    ) -> dict[str, Any]:
        """Find the target on the screen and click it with the real mouse.

        ref is set if the target is a known element. The click must then land
        on that element, because it is what the user may have approved.
        """
        if _CAPTCHA.search(target):
            raise ToolError("needs_user", "CAPTCHAs must be completed by the user.")
        report = _Report(tool, f"{reason.code}: {reason}")
        started = time.perf_counter()
        success = False
        try:
            result = await self._attempts(context, target, ref, approved, expected, report)
            success = True
            return result
        finally:
            await asyncio.to_thread(self._write, report, success, time.perf_counter() - started)

    async def type_text(
        self, context: ToolContext, ref: ElementRef, text: str, reason: ToolError
    ) -> None:
        """Replace the text of a field with the real keyboard. The caller checks it."""
        # Enter could send a message, so line breaks are never typed as keys.
        if "\n" in text or "\r" in text:
            raise reason
        await self.click(context, ref.label, reason, tool="type_text", ref=ref, approved=True)
        view = await self.look(context, ref.page)

        def check() -> None:
            self._stop.raise_if_stopped()
            if not view.window.is_active():
                raise VisionError("Another window became active, so typing was stopped.")

        with self._guard.watch_mouse():
            await self._on_desktop(lambda: real_input.replace_text(text, check))

    # Steps

    async def look(self, context: ToolContext, page: Page) -> View:
        """Bring the browser to the front and picture its page area."""
        await page.tab.send("Page.bringToFront")
        state = await page.call(await page.main_frame(), "page_state")
        width, height = state["width"] * state["scale"], state["height"] * state["scale"]
        process = context.session.process_id
        window = await self._on_desktop(lambda: desktop.find_page_window(process, width, height))
        if window is None:
            await self._on_desktop(lambda: desktop.restore_minimized(process))
            await asyncio.sleep(0.5)
            state = await page.call(await page.main_frame(), "page_state")
            width, height = state["width"] * state["scale"], state["height"] * state["scale"]
            window = await self._on_desktop(
                lambda: desktop.find_page_window(process, width, height)
            )
        if window is None:
            raise VisionError("The browser has no visible window, so vision cannot be used.")
        await self._on_desktop(window.bring_to_front)
        await asyncio.sleep(0.25)
        return View(window, await self._picture(context, page, window, state["scale"]), state["scale"])

    async def _picture(
        self, context: ToolContext, page: Page, window: PageWindow, scale: float
    ) -> Image.Image:
        private = await context.private_areas(page)
        image = await self._on_desktop(window.capture)
        black_out(image, private + await context.private_areas(page), scale)
        return image

    async def _attempts(
        self,
        context: ToolContext,
        target: str,
        ref: ElementRef | None,
        approved: bool,
        expected: str,
        report: _Report,
    ) -> dict[str, Any]:
        page = ref.page if ref else await context.page()
        await self._client.ensure_loaded()
        wrong: list[tuple[float, float]] = []
        for attempt in range(1, MAX_ATTEMPTS + 1):
            if ref is not None:
                await context.call(ref, "locate", ref.role, ref.name, True)  # scrolls to it
            view = await self.look(context, page)
            found = await self._client.locate(view.image, target, wrong)
            if found is None:
                report.attempts.append("target not found")
                await asyncio.sleep(0.5)
                continue
            page_x = found.x / GRID * view.image.width / view.scale
            page_y = found.y / GRID * view.image.height / view.scale
            place = await context.element_at(page, page_x, page_y)
            if place is None:
                report.attempts.append("the model pointed outside the page")
                wrong.append((found.x, found.y))
                continue
            if place["captcha"]:
                raise ToolError("needs_user", "CAPTCHAs must be completed by the user.")
            if ref is not None and not await self._is_on(ref, page_x, page_y):
                report.attempts.append("the model pointed at something else")
                wrong.append((found.x, found.y))
                continue
            asked = False
            if not approved:
                asked = await self._ask_if_needed(context, page, target, found, place)
                if asked and not await self._is_unchanged(context, page, view, found):
                    report.attempts.append("the page changed while the user was deciding")
                    continue
            outcome = await self._real_click(context, page, view, found, ref)
            result = {
                "clicked": target,
                "label": found.label[:100],
                "attempts": attempt,
                **outcome,
            }
            if not outcome["changed"]:
                report.attempts.append("the click changed nothing")
                wrong.append((found.x, found.y))
                if asked or approved:
                    break  # never repeat something the user approved once
                continue
            if expected:
                after = await self.look(context, page)
                if not await self._client.is_visible(after.image, expected):
                    report.attempts.append("clicked, but the expected result is not visible")
                    raise ToolError(
                        "not_verified", "The click changed the page, but not as expected."
                    )
            report.attempts.append("clicked and verified")
            return result
        raise ToolError("needs_user", f"The target could not be clicked. {_ASK_USER}")

    @staticmethod
    async def _is_on(ref: ElementRef, x: float, y: float) -> bool:
        try:
            box = await ref.page.call(ref.frame, "bounds", ref.local_id)
            if box is None:
                raise ToolError("stale_element", "The element is no longer on the page.")
            start = await ref.page.to_viewport(ref.frame, box["x"], box["y"])
        except FrameGoneError:
            raise ToolError("stale_element", "The element is no longer on the page.") from None
        return (
            start.x <= x <= start.x + box["width"] and start.y <= y <= start.y + box["height"]
        )

    @staticmethod
    async def _ask_if_needed(
        context: ToolContext, page: Page, target: str, found: Located, place: dict[str, Any]
    ) -> bool:
        """Apply the approval rules to the description, the label and the page."""
        control = place.get("control")
        if control and control["type"] == "file":
            raise ToolError("needs_user", "Choosing a file must be done by the user.")
        reason = reason_to_ask_before_click(control) if control else None
        if reason is None and place.get("unknown"):
            reason = "The page does not say what is at this place."
        if reason is None and (is_risky_text(target) or is_risky_text(found.label)):
            reason = "It may send, submit, buy or delete something."
        if reason is None:
            return False
        details = [f"Text on the target: {found.label[:100]}"] if found.label else []
        if control and control["form"]:
            details += [f"{item['name']}: {item['value']}" for item in control["form"]["fields"]]
        await context.gate.require(
            ApprovalRequest(
                "click with the real mouse on", target, reason, (await page.tab.info()).url,
                tuple(details),
            )
        )
        return True

    async def _is_unchanged(
        self, context: ToolContext, page: Page, before: View, found: Located
    ) -> bool:
        now = await self.look(context, page)
        if now.image.size != before.image.size:
            return False
        x, y = (int(v / GRID * size) for v, size in zip((found.x, found.y), now.image.size))
        return changed_pixels(around(before.image, x, y), around(now.image, x, y)) <= _SAME_PLACE

    async def _real_click(
        self,
        context: ToolContext,
        page: Page,
        view: View,
        found: Located,
        ref: ElementRef | None,
    ) -> dict[str, Any]:
        window = view.window
        area = await self._on_desktop(window.area)
        if (area.width, area.height) != view.image.size:
            return {"changed": False, "effects": []}  # resized meanwhile, so look again
        x, y = area.to_screen(found.x, found.y)

        def check() -> None:
            self._stop.raise_if_stopped()

        def press() -> None:
            if real_input.position() != (x, y):
                raise VisionError("The mouse was moved before the click.")
            if not window.is_on_top_at(x, y):
                raise VisionError("Another window is covering the browser.")
            real_input.click(check)

        with self._guard.watch_mouse():
            await self._on_desktop(lambda: real_input.move_to(x, y, check))
            # Compare from here on, so that hover effects do not count as a result.
            await asyncio.sleep(0.25)
            first = await self._picture(context, page, window, view.scale)
            await asyncio.sleep(0.25)
            second = await self._picture(context, page, window, view.scale)
            frame = ref.frame if ref else await page.main_frame()
            outcome = await context.act(
                page, frame, ref.local_id if ref else 0, lambda: self._on_desktop(press)
            )
        after = await self._picture(context, page, window, view.scale)
        usual = changed_pixels(first, second)
        seen = changed_pixels(second, after) > usual * 2 + _CLEAR_CHANGE
        arrived = ref is not None and outcome.received
        return {"changed": bool(outcome.effects or seen or arrived), **outcome.to_result()}

    def _write(self, report: _Report, success: bool, seconds: float) -> None:
        """Add one line to the local log. It contains no page text or typed text."""
        logger.info("Vision fallback for %s. Reason: %s", report.tool, report.reason)
        line = {
            "time": datetime.now().astimezone().isoformat(timespec="seconds"),
            "tool": report.tool,
            "reason": report.reason,
            "attempts": report.attempts,
            "success": success,
            "seconds": round(seconds, 1),
        }
        try:
            self._log_file.parent.mkdir(parents=True, exist_ok=True)
            with self._log_file.open("a", encoding="utf-8") as log:
                log.write(json.dumps(line, ensure_ascii=False) + "\n")
        except OSError:
            logger.warning("The fallback log could not be written.")
