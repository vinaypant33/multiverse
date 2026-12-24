"""Record how the user does a task, in the same form as the agent's own steps."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

from multiverse.agent.prompt import offered_tools, room_for_page
from multiverse.agent.view import describe_change, describe_page
from multiverse.learning.store import Example
from multiverse.tools import Toolbox

logger = logging.getLogger(__name__)

_PAUSE = 0.25
_CONTEXT, _ANSWER = 8192, 700


class Recorder:
    def __init__(self, tools: Toolbox, goal: str) -> None:
        self._tools, self._goal = tools, " ".join(goal.split())
        self._offered = json.dumps(offered_tools(Toolbox.schemas(), False))
        self._page: dict[str, Any] | None = None
        self._shown = ""
        self._typing: tuple[dict[str, Any], str] | None = None
        self._before: dict[str, Any] | None = None
        self._tabs: set[int] = set()
        self._history: list[str] = []
        self.steps: list[dict[str, Any]] = []
        self.missed = 0  # actions on something that was not in the page view
        self._watcher: asyncio.Task[None] | None = None

    async def start(self) -> None:
        await self._look()
        self._watcher = asyncio.create_task(self._watch())

    async def _watch(self) -> None:
        while True:
            await asyncio.sleep(_PAUSE)
            try:
                await self._look()
            except Exception:
                logger.exception("The recorder could not look at the page.")

    async def _look(self) -> None:
        listing = await self._tools.run("list_tabs")
        if not listing.success:
            return
        tabs = listing.result["tabs"]
        numbers = {tab["tab_id"] for tab in tabs}
        new = numbers - self._tabs
        if self._tabs and new:
            await self._tools.run("switch_tab", {"tab_id": max(new)})
        elif self._tabs - numbers and tabs and not any(tab.get("current") for tab in tabs):
            await self._tools.run("switch_tab", {"tab_id": tabs[-1]["tab_id"]})
        self._tabs = numbers
        await self._tools.watch_user(self._action)
        view = await self._tools.run("read_page", {"whole_page": True})
        if not view.success:
            return
        page = view.result
        room = room_for_page(_CONTEXT, self._offered, self._goal, self._history, _ANSWER)
        if self._before is not None and page != self._before:
            self._history[-1] += " " + describe_change(self._before, page)
            self._before = None
        self._page, self._shown = page, describe_page(page, tabs, True, room, False)

    def _action(self, action: dict[str, Any]) -> None:
        """Called for everything the user does, in the right order."""
        kind = action["kind"]
        if self._page is None:
            return
        if kind == "private":
            line = "- The user took care of the login step."
            if not self._history or self._history[-1] != line:
                self._history.append(line)
            return
        if kind == "begin":
            self._typing = (self._page, self._shown)
            return
        page, shown = self._page, self._shown
        if kind == "type":
            page, shown = self._typing or (page, shown)
            self._typing = None
        element = next(
            (item for item in page["elements"]
             if (item["role"], item["name"]) == (action["role"], action["name"])), None,
        )
        if element is None:
            self.missed += 1
            return
        tool, arguments = {
            "click": ("click", {"element_id": element["id"]}),
            "type": ("type_text", {"element_id": element["id"], "text": action.get("text", "")}),
            "select": ("select_option",
                       {"element_id": element["id"], "option": action.get("text", "")}),
            "enter": ("press_key", {"key": "Enter"}),
        }[kind]
        self._add(tool, arguments, shown, f'{element["role"]} "{element["name"]}"')
        self._before = page

    def _add(self, tool: str, arguments: dict[str, Any], shown: str, target: str) -> None:
        self.steps.append(
            {"page": shown, "history": list(self._history), "note": "", "tool": tool,
             "arguments": arguments, "outcome": "ok", "success": True}
        )
        rest = "".join(
            f", {key}={json.dumps(value, ensure_ascii=False)[:120]}"
            for key, value in arguments.items() if key != "element_id"
        )
        self._history.append(f"{len(self.steps)}. {tool} {target}{rest} -> ok")

    async def finish(self, answer: str) -> Example:
        """End the recording. The answer is what the agent should say at the end."""
        await self.cancel()
        await self._look()
        self._add("finish", {"success": True, "answer": answer.strip()}, self._shown, "")
        return Example(self._goal, "demonstration", "done", True, self.steps)

    async def cancel(self) -> None:
        if self._watcher:
            self._watcher.cancel()
            await asyncio.gather(self._watcher, return_exceptions=True)
            self._watcher = None
