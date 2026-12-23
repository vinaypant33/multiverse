"""What the tools share: the current tab, element IDs and verified actions."""

from __future__ import annotations

import asyncio
import itertools
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from multiverse.browser.page import Dialog, Frame, Page
from multiverse.browser.session import BrowserSession, TabInfo
from multiverse.errors import FrameGoneError, ToolError
from multiverse.safety import ApprovalRequest, SafetyGate
from multiverse.vision.fallback import VisionFallback

Box = tuple[float, float, float, float]

_EFFECT_SECONDS = 1.0
_LOCATE_SECONDS = 3.0


@dataclass(frozen=True)
class ElementRef:
    page: Page
    frame: Frame
    local_id: int
    role: str
    name: str

    @property
    def label(self) -> str:
        return f'{self.role} "{self.name}"' if self.name else f"unnamed {self.role}"


@dataclass
class Outcome:
    """What happened after an action."""

    received: bool = False
    effects: list[str] = field(default_factory=list)
    details: dict[str, Any] = field(default_factory=dict)

    def to_result(self) -> dict[str, Any]:
        return {"effects": self.effects, **self.details}


class ToolContext:
    def __init__(
        self,
        session: BrowserSession,
        gate: SafetyGate,
        screenshots: Path,
        vision: VisionFallback | None = None,
    ) -> None:
        self.session = session
        self.vision = vision
        self.gate = gate
        self.screenshots = screenshots
        self._pages: dict[str, Page] = {}
        self._current: str | None = None
        self._elements: dict[int, ElementRef] = {}
        self._known: dict[tuple[str, str, str, int], int] = {}
        self._element_ids = itertools.count(1)
        self._tab_numbers: dict[str, int] = {}
        self._next_tab_number = itertools.count(1)

    # Tabs

    async def tabs(self) -> dict[int, TabInfo]:
        """Open tabs by a short number that never changes or gets reused."""
        tabs = await self.session.list_tabs()
        for tab in tabs:
            if tab.id not in self._tab_numbers:
                self._tab_numbers[tab.id] = next(self._next_tab_number)
        return {self._tab_numbers[tab.id]: tab for tab in tabs}

    @property
    def current_tab(self) -> str | None:
        return self._current

    async def page(self) -> Page:
        """The page of the current tab."""
        if self._current is None:
            self._current = (await self.session.first_tab()).id
            await self.tabs()
        open_tabs = {tab.id for tab in await self.session.list_tabs()}
        for closed in [tab_id for tab_id in self._pages if tab_id not in open_tabs]:
            self._pages.pop(closed).stop()
        if self._current not in open_tabs:
            raise ToolError("tab_closed", "The current tab was closed. Use switch_tab.")
        if self._current not in self._pages:
            page = Page(
                self.session, await self.session.attach(self._current), self._answer_dialog
            )
            await page.start()
            self._pages[self._current] = page
        return self._pages[self._current]

    async def switch(self, tab: TabInfo) -> None:
        await self.session.connection.send("Target.activateTarget", {"targetId": tab.id})
        self._current = tab.id
        await self.page()

    def close(self) -> None:
        for page in self._pages.values():
            page.stop()
        self._pages.clear()

    async def _answer_dialog(self, dialog: Dialog) -> bool:
        if dialog.type == "alert":
            return True
        page = self._pages.get(self._current or "")
        url = (await page.tab.info()).url if page else ""
        return await self.gate.ask(
            ApprovalRequest(
                "answer OK to", "a question from the page", "The page asks to confirm.", url,
                (dialog.message[:300],),
            )
        )

    # Elements

    async def read(self, whole_page: bool, text_limit: int) -> dict[str, Any]:
        """Read every frame and give each element a number that stays the same."""
        page = await self.page()
        main: dict[str, Any] = {}
        elements: list[dict[str, Any]] = []
        texts: list[str] = []
        needs_user: str | None = None
        above = below = 0
        for frame in await page.frames():
            try:
                if frame.parent is not None:
                    place = await page.to_viewport(frame, 0, 0)
                    if not place.visible or not (place.on_screen or whole_page):
                        continue
                view = await page.call(frame, "read_page", whole_page, text_limit)
            except FrameGoneError:
                if frame.parent is None:
                    raise
                continue
            if frame.parent is None:
                main = view
            above += view["above"]
            below += view["below"]
            if view["text"]:
                texts.append(view["text"])
            if view["captcha"]:
                needs_user = "captcha"
            elif view["login"]:
                needs_user = needs_user or "login"
            for element in view["elements"]:
                element["id"] = self._number(page, frame, element)
                elements.append(element)
        info = await page.tab.info()
        return {
            "url": info.url,
            "title": main["title"],
            "elements": elements,
            "text": " ".join(texts)[:text_limit],
            "above": above,
            "below": below,
            "needs_user": needs_user,
        }

    def _number(self, page: Page, frame: Frame, element: dict[str, Any]) -> int:
        key = (page.tab.id, frame.id, frame.loader_id, element["id"])
        if key not in self._known:
            self._known[key] = next(self._element_ids)
        number = self._known[key]
        self._elements[number] = ElementRef(
            page, frame, element["id"], element["role"], element["name"]
        )
        return number

    async def element(self, number: int) -> ElementRef:
        ref = self._elements.get(number)
        page = await self.page()
        if ref is None or ref.page is not page:
            raise ToolError("unknown_element", f"There is no element {number}. Use read_page.")
        return ref

    async def inspect(self, ref: ElementRef) -> dict[str, Any]:
        details = await self.call(ref, "inspect_element")
        if details is None:
            raise_for_status("gone")
        if (details["role"], details["name"]) != (ref.role, ref.name):
            raise_for_status("changed")
        return details

    async def call(self, ref: ElementRef, snippet: str, *arguments: Any) -> Any:
        try:
            return await ref.page.call(ref.frame, snippet, ref.local_id, *arguments)
        except FrameGoneError:
            raise_for_status("gone")

    async def private_areas(self, page: Page) -> list[Box]:
        """Where private fields are, as left, top, right and bottom."""
        areas = []
        for frame in await page.frames():
            try:
                for box in await page.call(frame, "private_areas"):
                    start = await page.to_viewport(frame, box["x"], box["y"])
                    areas.append(
                        (start.x, start.y, start.x + box["width"], start.y + box["height"])
                    )
            except FrameGoneError:
                if frame.parent is None:
                    raise
        return areas

    async def element_at(self, page: Page, x: float, y: float) -> dict[str, Any] | None:
        """The control at a point of the tab, looking into nested frames.

        None means that the point is outside the page.
        """
        frames = await page.frames()
        current = frames[0]
        while True:
            place = await page.call(current, "element_at", x, y)
            if place is None or place["captcha"] or "frame" not in place:
                return place
            x, y = x - place["frame"]["x"], y - place["frame"]["y"]
            for child in frames:
                if child.parent is current:
                    start = await page.to_viewport(child, 0, 0)
                    offset = await page.to_viewport(current, place["frame"]["x"], place["frame"]["y"])
                    if abs(start.x - offset.x) < 1 and abs(start.y - offset.y) < 1:
                        current = child
                        break
            else:
                return {"captcha": False, "unknown": True}

    async def focused(self) -> tuple[Frame, dict[str, Any]] | None:
        """The element that receives key presses, searching all frames."""
        page = await self.page()
        found = None
        for frame in await page.frames():
            try:
                active = await page.call(frame, "focused_element")
            except FrameGoneError:
                continue
            if active is not None and (found is None or active["id"]):
                found = (frame, active)
        return found

    async def locate(self, ref: ElementRef) -> tuple[float, float]:
        """Scroll to an element and return a point that a click will reach."""
        status: dict[str, Any] = {}
        previous: tuple[float, float] | None = None
        loop = asyncio.get_running_loop()
        deadline = loop.time() + _LOCATE_SECONDS
        # A long animation that does not move the element should not block it.
        patience = loop.time() + _LOCATE_SECONDS / 2
        scroll = True
        while loop.time() < deadline:
            status = await self.call(ref, "locate", ref.role, ref.name, scroll)
            scroll = False
            if status["status"] in ("gone", "changed"):
                break
            if status["status"] == "ok":
                try:
                    point = await ref.page.to_viewport(ref.frame, status["x"], status["y"])
                except FrameGoneError:
                    raise_for_status("gone")
                if not point.reachable:
                    status = {"status": "covered", "by": ""}
                elif previous == (point.x, point.y) and (
                    not status["animating"] or loop.time() > patience
                ):
                    return previous  # it has stopped moving
                previous = (point.x, point.y)
            else:
                previous = None
            await asyncio.sleep(0.06)
        if status["status"] == "ok":
            status = {"status": "moving"}
        raise_for_status(status["status"], status.get("by", ""))

    # Actions

    async def act(
        self, page: Page, frame: Frame, local_id: int, action: Callable[[], Awaitable[None]]
    ) -> Outcome:
        """Do something and observe what it changed."""
        outcome = Outcome()
        tabs_before = {tab.id for tab in await self.session.list_tabs()}
        navigations, dialogs = page.navigations, len(page.dialogs)
        await page.call(frame, "watch_start", local_id)
        await action()
        replaced = changed = False
        loop = asyncio.get_running_loop()
        started = loop.time()
        while True:
            if not replaced:
                try:
                    state = await page.call(frame, "watch_state")
                    replaced = state is None
                except FrameGoneError:
                    state, replaced = None, True
                if state:
                    outcome.received |= state["received"]
                    changed |= state["changed"]
            new_tabs = [
                number
                for number, tab in (await self.tabs()).items()
                if tab.id not in tabs_before
            ]
            navigated = page.navigations > navigations or page.loading
            elapsed = loop.time() - started
            happened = replaced or changed or navigated or new_tabs or len(page.dialogs) > dialogs
            if elapsed > _EFFECT_SECONDS or (happened and elapsed > 0.2):
                break
            await asyncio.sleep(0.05)
        if not replaced:
            try:
                await page.call(frame, "watch_stop")
            except FrameGoneError:
                pass
        if navigated:
            loaded = await page.settle()
            outcome.effects.append("navigated")
            outcome.details["url"] = (await page.tab.info()).url
            if not loaded:
                outcome.details["still_loading"] = True
        elif changed or replaced:
            outcome.effects.append("page_changed")
        if new_tabs:
            outcome.effects.append("new_tab")
            outcome.details["new_tab"] = new_tabs[0]
        if len(page.dialogs) > dialogs:
            outcome.effects.append("dialog")
            outcome.details["dialogs"] = [
                {"type": dialog.type, "message": dialog.message[:300]}
                for dialog in page.dialogs[dialogs:]
            ]
        outcome.received |= bool(navigated or replaced or new_tabs or len(page.dialogs) > dialogs)
        return outcome


_STATUS = {
    "gone": ("stale_element", "The element is no longer on the page. Use read_page."),
    "changed": ("stale_element", "The element has changed. Use read_page."),
    "hidden": ("not_visible", "The element is not visible."),
    "disabled": ("disabled", "The element is disabled."),
    "covered": ("covered", "Something else covers the element."),
    "moving": ("not_ready", "The element does not stop moving."),
}


def raise_for_status(status: str, covered_by: str = "") -> None:
    code, message = _STATUS[status]
    if covered_by:
        message = f'"{covered_by}" covers the element. Close it first.'
    raise ToolError(code, message)
