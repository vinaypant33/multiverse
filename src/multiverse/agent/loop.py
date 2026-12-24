"""The agent: observe the page, choose one tool, run it, check what happened."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from collections import Counter
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from types import TracebackType
from typing import Any
from urllib.parse import urlsplit

import httpx

from multiverse.agent.prompt import add_plan, build_check, build_messages, offered_tools, room_for_page
from multiverse.agent.settings import AgentSettings
from multiverse.agent.view import FULL_TEXT, describe_change, describe_element, describe_page
from multiverse.errors import ModelError, StoppedError
from multiverse.models import ModelServer
from multiverse.tools import Toolbox

logger = logging.getLogger(__name__)

HISTORY_STEPS = 10
ANSWER_TOKENS = 700
PLAN_TOKENS = 200
CHECK_TOKENS = 300
MAX_DOUBTS = 3
MAX_UNSENT_WARNINGS = 2
MAX_REPEATS = 3
MAX_IN_A_ROW = 4  # every fourth identical step is refused, even if the page changes
MAX_BAD_ANSWERS = 3
MAX_CAPTCHA_REQUESTS = 2
_PRIVATE = re.compile(
    r"passw|passcode|\botp\b|one.?time|\bpin\b|\bcvv|\bcvc|card.?number|पासवर्ड|ओटीपी|पिन\b", re.I
)
_HANDOVER = {
    "captcha": "The page shows a CAPTCHA. Please solve it yourself, then continue.",
    "login": "The page asks for a login. Please log in yourself, then continue.",
}

# Gets a question and returns the user's answer, or None if there is none.
Asker = Callable[[str], Awaitable[str | None]]


@dataclass(frozen=True)
class Step:
    number: int
    note: str
    tool: str
    arguments: dict[str, Any]
    success: bool
    outcome: str
    method_used: str
    duration: float
    # What the model saw when it chose this step. Only the learning system uses it.
    page: str = field(default="", repr=False)
    history: tuple[str, ...] = field(default=(), repr=False)


@dataclass
class AgentResult:
    """status is one of: done, failed, not_approved, needs_user, stopped,
    step_limit, time_limit, repeating, error."""

    status: str
    answer: str
    steps: list[Step] = field(default_factory=list)
    seconds: float = 0.0  # without the time spent waiting for the user

    @property
    def success(self) -> bool:
        return self.status == "done"

    @property
    def fallbacks(self) -> int:
        return sum(step.method_used == "vision" for step in self.steps)


class _End(Exception):
    def __init__(self, status: str, answer: str) -> None:
        super().__init__(answer)
        self.status, self.answer = status, answer


class Agent:
    """Completes one goal at a time.

    ask gets questions for the user, also when a CAPTCHA or login needs them.
    on_step is told about every finished step. A model that is passed in stays
    loaded and can be shared; otherwise the agent looks after its own.
    """

    def __init__(
        self,
        tools: Toolbox,
        settings: AgentSettings | None = None,
        *,
        ask: Asker | None = None,
        on_step: Callable[[Step], None] | None = None,
        model: ModelServer | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._tools = tools
        self._settings = settings = settings or AgentSettings()
        self._ask = ask
        self._on_step = on_step
        self._owns_model = model is None
        self._model = model or ModelServer(
            settings.base_url,
            settings.model,
            context_length=settings.context_length,
            request_timeout=settings.request_timeout,
            load_timeout=settings.load_timeout,
            transport=transport,
        )
        self._offered = offered_tools(Toolbox.schemas(), tools.has_vision)
        self._names = {item["function"]["name"] for item in self._offered}
        self._offered_text = json.dumps(self._offered)
        self._busy = False
        self._may_go_on = asyncio.Event()
        self._may_go_on.set()

    @property
    def is_paused(self) -> bool:
        return not self._may_go_on.is_set()

    def pause(self) -> None:
        """Finish the current step, then wait for resume()."""
        self._may_go_on.clear()

    def resume(self) -> None:
        self._may_go_on.set()

    async def _wait_while_paused(self, task: _Task) -> None:
        if self.is_paused:
            started = time.monotonic()
            try:
                await self._tools.stop.run(self._may_go_on.wait())
            finally:
                task.waited += time.monotonic() - started

    async def run(self, goal: str) -> AgentResult:
        """Work on a goal, starting from the current page."""
        goal = " ".join(goal.split())
        if not goal:
            raise ValueError("The goal is empty.")
        if self._busy:
            raise RuntimeError("The agent is already working on a goal.")
        self._busy = True
        self._may_go_on.set()
        task = _Task(goal)
        result = AgentResult("error", "", task.steps)
        waited_before = self._tools.waited_for_user
        try:
            await self._tools.stop.run(self._model.ensure_loaded())
            task.started = time.monotonic()
            await self._work(task, waited_before)
        except _End as end:
            result.status, result.answer = end.status, end.answer
        except StoppedError as error:
            result.status, result.answer = "stopped", str(error)
        except ModelError as error:
            result.answer = str(error)
        finally:
            self._busy = False
        result.seconds = round(self._elapsed(task, waited_before), 2)
        return result

    async def close(self) -> None:
        """Unload the model again if the agent loaded it."""
        if self._owns_model:
            await self._model.close()

    async def __aenter__(self) -> Agent:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self.close()

    def _elapsed(self, task: _Task, waited_before: float) -> float:
        waiting = task.waited + self._tools.waited_for_user - waited_before
        return max(0.0, time.monotonic() - task.started - waiting)

    async def _work(self, task: _Task, waited_before: float) -> None:
        for number in range(1, self._settings.max_steps + 1):
            await self._wait_while_paused(task)
            page, shown = await self._observe(task)
            if task.before is not None:
                task.history[-1] += " " + describe_change(task.before, page)
                task.before = None
            while await self._hand_over(task, page):
                page, shown = await self._observe(task)
            if self._elapsed(task, waited_before) > self._settings.max_seconds:
                raise _End("time_limit", "The task took too long, so it was stopped.")
            name, arguments, note = await self._choose(task, shown)
            if self.is_paused:
                await self._wait_while_paused(task)
                continue  # the page may be different now, so choose again
            await self._act(task, number, name, arguments, note, page, shown)
        raise _End("step_limit", f"The goal was not reached in {self._settings.max_steps} steps.")

    # Observe

    async def _observe(self, task: _Task) -> tuple[dict[str, Any], str]:
        page = await self._read(whole_page=True)
        whole_page = not page.get("not_listed") and len(page["page_text"]) < FULL_TEXT
        if not whole_page:
            page = await self._read(whole_page=False)
        tabs = (await self._tool("list_tabs"))["tabs"]
        room = room_for_page(
            self._model.context_length,
            self._offered_text,
            task.goal,
            task.recent(),
            PLAN_TOKENS + ANSWER_TOKENS,
        )
        shown = describe_page(page, tabs, whole_page, room, self._tools.has_vision)
        task.known += f"\n{shown}"
        return page, shown

    async def _read(self, whole_page: bool) -> dict[str, Any]:
        return await self._tool("read_page", whole_page=whole_page)

    async def _tool(self, name: str, **arguments: Any) -> dict[str, Any]:
        """Run a tool that only looks. A page that is just changing gets time."""
        for attempt in range(4):
            outcome = await self._tools.run(name, arguments)
            if outcome.success:
                return outcome.result
            if outcome.error.code == "stopped":
                raise StoppedError(outcome.error.message)
            if outcome.error.code == "tab_closed":
                tabs = await self._tools.run("list_tabs")
                if tabs.success and tabs.result["tabs"]:
                    await self._tools.run("switch_tab", {"tab_id": tabs.result["tabs"][0]["tab_id"]})
            await asyncio.sleep(0.3 * (attempt + 1))
        raise _End("error", outcome.error.message)

    # Let the user take over

    async def _hand_over(self, task: _Task, page: dict[str, Any]) -> bool:
        """Pause for a CAPTCHA or login. True means that the page must be read again."""
        kind = page.get("needs_user")
        if not kind:
            return False
        place = (kind, urlsplit(page["url"])._replace(query="", fragment="").geturl())
        task.handovers[place] += 1
        if kind == "login" and task.handovers[place] > 1:
            return False  # the user has seen it and wants to continue
        if task.handovers[place] > MAX_CAPTCHA_REQUESTS:
            raise _End("needs_user", _HANDOVER[kind])
        await self._pause(task, _HANDOVER[kind])
        task.history.append(f"- The user took care of the {kind} step.")
        return True

    async def _pause(self, task: _Task, request: str) -> str:
        """Ask the user something. Without an answer the task ends."""
        if self._ask is None:
            raise _End("needs_user", request)
        started = time.monotonic()
        try:
            reply = await self._tools.stop.run(self._ask(request))
        finally:
            task.waited += time.monotonic() - started
        if reply is None:
            raise _End("needs_user", request)
        return reply

    # Choose

    async def _choose(self, task: _Task, shown: str) -> tuple[str, dict[str, Any], str]:
        messages = build_messages(task.goal, task.recent(), shown)
        plan = await self._ask_model(messages, "none", PLAN_TOKENS)
        note = " ".join((plan.get("content") or "").split())[:500]
        hint = ""
        for _ in range(MAX_BAD_ANSWERS):
            message = await self._ask_model(
                add_plan(messages, note or "-", hint), "required", ANSWER_TOKENS
            )
            try:
                call = (message.get("tool_calls") or [])[0]["function"]
                arguments = json.loads(call["arguments"] or "{}")
                if call["name"] in self._names:
                    return call["name"], arguments, note
                problem = "There is no tool with that name."
            except (IndexError, KeyError, TypeError, ValueError, AttributeError):
                problem = "That was not a valid tool call."
            logger.info("Unusable answer from the model: %s", problem)
            hint = f"Your last answer could not be used. {problem} Call one of the given tools."
        raise _End("error", "The model did not give usable tool calls.")

    async def _ask_model(
        self, messages: list[dict[str, Any]], tool_choice: str, max_tokens: int
    ) -> dict[str, Any]:
        # The tools are sent both times, so that the server can reuse its work.
        return await self._tools.stop.run(
            self._model.chat(
                messages, tools=self._offered, tool_choice=tool_choice, max_tokens=max_tokens
            )
        )

    async def _doubt(self, task: _Task, shown: str, answer: str) -> str:
        """What speaks against calling the goal reached, or an empty text."""
        message = await self._tools.stop.run(
            self._model.chat(
                build_check(task.goal, task.history, shown, answer), max_tokens=CHECK_TOKENS
            )
        )
        text = " ".join((message.get("content") or "").split())
        findings, _, verdict = text.rpartition("Verdict:")
        if verdict.strip(" *.").casefold() == "complete" and "no proof" not in findings.casefold():
            return ""
        return findings[-300:] or "no clear verdict."

    # Run and verify

    async def _act(
        self,
        task: _Task,
        number: int,
        name: str,
        arguments: dict[str, Any],
        note: str,
        page: dict[str, Any],
        shown: str,
    ) -> None:
        names = {item["id"]: f'{item["role"]} "{item["name"]}"' for item in page["elements"]}

        seen_history = tuple(task.recent())

        def record(success: bool, outcome: str, method: str = "none", duration: float = 0) -> None:
            step = Step(number, note, name, arguments, success, outcome, method, duration, shown,
                        seen_history)
            task.steps.append(step)
            # An ID says nothing later, so the name is remembered instead.
            values = ", ".join(
                names.get(value, str(value))
                if key == "element_id"
                else f"{key}={json.dumps(value, ensure_ascii=False)[:120]}"
                for key, value in arguments.items()
            )
            task.history.append(f"{number}. {name} {values} -> {outcome}"[:700])
            if self._on_step:
                self._on_step(step)

        if name == "finish":
            answer = str(arguments.get("answer", "")).strip()
            success = arguments.get("success") is True
            if task.unsent:
                fields = ", ".join(dict.fromkeys(task.unsent))
                task.unsent_warnings += 1
                if task.unsent_warnings <= MAX_UNSENT_WARNINGS:
                    record(
                        False,
                        f"NOT FINISHED: {fields} was filled in, but nothing was pressed after "
                        "that, so it was not sent, searched or saved. Press the button for it now.",
                    )
                    return
                answer = f"{answer} (Filled in but not sent or saved: {fields}.)".strip()
            doubt = await self._doubt(task, shown, answer) if success else ""
            if doubt:
                task.doubts += 1
                record(False, f"NOT FINISHED. A check found parts without proof: {doubt}")
                if task.doubts >= MAX_DOUBTS:
                    raise _End("failed", "The result could not be confirmed. Please check the page.")
                return
            if not success and not task.gave_up:
                task.gave_up = True
                record(
                    False,
                    "NOT YET: try one other way first. Is something typed but not sent? Is there "
                    "a button, link or other word to try? If not, call finish again.",
                )
                return
            record(success, "finished")
            raise _End("done" if success else "failed", answer)

        action = json.dumps([name, arguments], sort_keys=True)
        task.in_a_row = task.in_a_row + 1 if action == task.last_action else 1
        task.last_action = action
        if (action, shown) in task.seen or task.in_a_row % MAX_IN_A_ROW == 0:
            task.repeats += 1
            if task.repeats >= MAX_REPEATS:
                record(False, "repeated")
                raise _End("repeating", "The same step was repeated without any progress.")
            record(
                False,
                "NOT DONE: you already did exactly this. Do something else, or call finish.",
            )
            return

        task.seen.add((action, shown))

        if name == "ask_user":
            question = str(arguments.get("question", "")).strip()[:500]
            if _PRIVATE.search(question):
                await self._pause(
                    task, "This step needs private data. Please enter it in the browser yourself."
                )
                record(True, "The user entered the private data in the browser.")
            else:
                reply = (await self._pause(task, question))[:1000]
                task.known += f"\n{reply}"
                record(True, f"The user answered: {reply}")
            return

        invented = _invented(str(arguments.get("text", "")), task.known)
        if name == "type_text" and invented:
            record(
                False,
                f"NOT DONE: the user never gave '{invented}'. Never make up such details. "
                "Use ask_user to ask for it.",
            )
            return

        outcome = await self._tools.run(name, arguments)
        if outcome.success:
            if "new_tab" in outcome.result:
                # People look at a tab that opens, so the agent does too.
                await self._tools.run("switch_tab", {"tab_id": outcome.result["new_tab"]})
            again = f" This was time {task.in_a_row} in a row." if task.in_a_row > 1 else ""
            record(True, _summary(outcome.result) + again, outcome.method_used, outcome.duration)
            if outcome.method_used == "vision":
                # A drawing has no text to compare, but the picture was checked.
                task.history[-1] += " The picture changed, so this step is done."
            else:
                task.before = page
            self._note_unsent(task, name, arguments, page, outcome.result)
            return
        error = outcome.error
        # The agent reads the page by itself, so the model must not look for that tool.
        message = error.message.replace(" Use read_page.", " Look at the current page again.")
        record(False, f"FAILED: {message}", outcome.method_used, outcome.duration)
        if error.code == "stopped":
            raise _End("stopped", error.message)
        if error.code in ("not_approved", "needs_approval"):
            # A model that is told no tends to look for a way around it.
            raise _End("not_approved", error.message)
        if error.code == "disconnected":
            raise _End("error", error.message)
        if error.code == "needs_user":
            await self._pause(task, error.message)
            task.history.append("- The user did this step in the browser.")

    @staticmethod
    def _note_unsent(
        task: _Task,
        name: str,
        arguments: dict[str, Any],
        page: dict[str, Any],
        result: dict[str, Any],
    ) -> None:
        """Remember fields that were filled in until something is pressed."""
        element = next(
            (item for item in page["elements"] if item["id"] == arguments.get("element_id")), None
        )
        if element and (name in ("type_text", "select_option") or "checked" in result):
            task.unsent.append(f'"{element["name"]}"')
        elif name in ("click", "click_by_description", "press_key") and result.get("effects"):
            task.unsent.clear()


class _Task:
    """What the agent remembers while it works on one goal."""

    def __init__(self, goal: str) -> None:
        self.goal = goal
        self.known = goal  # everything the user or a page has said
        self.started = time.monotonic()
        self.waited = 0.0
        self.steps: list[Step] = []
        self.history: list[str] = []
        self.seen: set[tuple[str, str]] = set()
        self.handovers: Counter[tuple[str, str]] = Counter()
        self.repeats = 0
        self.doubts = 0
        self.gave_up = False
        self.unsent: list[str] = []
        self.unsent_warnings = 0
        self.in_a_row = 0
        self.last_action = ""
        self.before: dict[str, Any] | None = None  # the page before the last action

    def recent(self) -> list[str]:
        return self.history[-HISTORY_STEPS:]


def _invented(text: str, known: str) -> str | None:
    """An email address or long number that appears nowhere, so the model made it up."""
    for address in re.findall(r"[^\s@,;<>]+@[^\s@,;<>]+", text):
        if address.casefold().strip(".") not in known.casefold():
            return address
    digits = re.sub(r"[\s().+-]", "", known)
    for number in re.findall(r"\+?\d[\d\s().-]{4,}\d", text):
        if re.sub(r"\D", "", number) not in digits:
            return number
    return None


def _summary(result: dict[str, Any]) -> str:
    """The result of a tool in one line for the model."""
    result = dict(result)
    effects = result.pop("effects", None)
    if "elements" in result:
        found = "; ".join(describe_element(element) for element in result["elements"])
        return f"found: {found}"
    parts = ["ok"]
    if "field" in result:
        parts.append("typed, but not sent or searched yet")
    if effects is not None:
        parts.append("changed: " + ", ".join(effects) if effects else "nothing visible changed")
    if "new_tab" in result:
        parts.append(f"opened tab {result.pop('new_tab')}, which is now the current tab")
    for name in ("value", "selected", "checked", "url", "title", "dialogs", "http_status"):
        if name in result:
            parts.append(f"{name}: {json.dumps(result[name], ensure_ascii=False)[:200]}")
    return "; ".join(parts).replace("</page>", "")
