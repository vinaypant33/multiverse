"""One place that runs tasks for the app, voice and the local API.

Only one task runs at a time. Questions wait here until any of them answers.
"""

from __future__ import annotations

import asyncio
import itertools
import logging
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass, field, replace
from typing import Any, Literal

import httpx

from multiverse.agent import Agent, AgentResult, Step
from multiverse.errors import MultiverseError, ProfileError
from multiverse.evaluation import Report, run_tasks
from multiverse.evaluation.heldout import HELD_OUT
from multiverse.history import HistoryStore
from multiverse.learning import LearningStore, Recorder, example_from_result
from multiverse.learning.release import Decision, ReleaseBook
from multiverse.models import ModelServer
from multiverse.preferences import Preferences
from multiverse.profiles import ProfileManager
from multiverse.safety import ApprovalRequest, StopController
from multiverse.tools import Toolbox

logger = logging.getLogger(__name__)

QUESTION_SECONDS = 600.0
MODEL_IDLE_SECONDS = 300.0  # then the graphics card is free for other programs
# Called with the kind of event and its data, always from the service's own loop.
Watcher = Callable[[str, dict[str, Any]], None]


class BusyError(MultiverseError):
    """Another task is running."""


@dataclass
class Question:
    """Something the user must decide or answer."""

    id: int
    task_id: int
    kind: Literal["approval", "question"]
    text: str
    details: list[str] = field(default_factory=list)
    reason: str = ""
    page_url: str = ""
    answer: asyncio.Future[Any] = field(default_factory=asyncio.Future, repr=False)

    def to_dict(self) -> dict[str, Any]:
        return {
            name: getattr(self, name)
            for name in ("id", "task_id", "kind", "text", "details", "reason", "page_url")
        }


@dataclass
class SpokenHelper:
    """Lets voice control answer the questions of tasks it started."""

    approve: Callable[[ApprovalRequest], Awaitable[bool]]
    ask: Callable[[str], Awaitable[str | None]]


class Service:
    def __init__(
        self,
        manager: ProfileManager,
        history: HistoryStore,
        preferences: Preferences | None = None,
        *,
        headless: bool = False,
        transport: httpx.AsyncBaseTransport | None = None,
        learning: LearningStore | None = None,
    ) -> None:
        self.manager, self.history = manager, history
        self.preferences = preferences or Preferences()
        self.stop_signal = StopController()
        self.helper: SpokenHelper | None = None
        self._headless, self._transport = headless, transport
        self.learning = learning
        self._unjudged: dict[int, tuple[str, AgentResult]] = {}
        self._recording: tuple[Recorder, Toolbox] | None = None
        self._reserved = ""  # why no task may start now
        self._watchers: list[Watcher] = []
        self._questions: dict[int, Question] = {}
        self._question_ids = itertools.count(1)
        self._running: asyncio.Task[AgentResult] | None = None
        self._task_id = 0
        self._source = ""
        self._agent: Agent | None = None
        self._tools: Toolbox | None = None
        self._model: ModelServer | None = None
        self._model_for: Any = None
        self._unloading: asyncio.Task[None] | None = None

    # Events

    def watch(self, watcher: Watcher) -> None:
        self._watchers.append(watcher)

    def _tell(self, event: str, /, **data: Any) -> None:
        for watcher in self._watchers:
            try:
                watcher(event, data)
            except Exception:
                logger.exception("An event could not be delivered.")

    # Tasks

    @property
    def current(self) -> int | None:
        """The number of the running task."""
        return self._task_id if self._running and not self._running.done() else None

    @property
    def is_paused(self) -> bool:
        return bool(self._agent and self._agent.is_paused)

    def start(self, goal: str, profile: str, source: str = "app", url: str = "") -> int:
        """Start a task and return its number at once."""
        self._refuse_if_busy()
        if not goal.strip():
            raise ValueError("The goal is empty.")
        self.manager.get(profile)  # refuses unknown profiles
        self.stop_signal.resume()
        self._task_id = self.history.start(source, profile, goal)
        self._source = source
        self._running = asyncio.create_task(self._run(self._task_id, goal, profile, url))
        self._tell("started", task_id=self._task_id, source=source, goal=goal)
        return self._task_id

    def _refuse_if_busy(self) -> None:
        if self.current is not None:
            raise BusyError("Another task is running. Stop it first.")
        if self._reserved:
            raise BusyError(self._reserved)

    async def wait(self) -> AgentResult | None:
        return await asyncio.shield(self._running) if self._running else None

    async def _run(self, task_id: int, goal: str, profile: str, url: str) -> AgentResult:
        settings = self.preferences
        try:
            opened = await self._open(profile)
            vision = settings.vision() if settings.use_vision and not self._headless else None
            async with (
                Toolbox(
                    opened.session, approver=self._approve, stop=self.stop_signal, vision=vision
                ) as tools,
                Agent(
                    tools, settings.agent(), ask=self._ask, model=await self._get_model(),
                    on_step=lambda step: self._step(task_id, step),
                ) as agent,
            ):
                self._tools, self._agent = tools, agent
                if url:
                    page = await tools.run("open_url", {"url": url})
                    if not page.success:
                        raise MultiverseError(page.error.message)
                result = await agent.run(goal)
        except MultiverseError as error:
            result = AgentResult("error", str(error))
        except Exception:
            logger.exception("The task failed unexpectedly.")
            result = AgentResult("error", "The task failed unexpectedly.")
        finally:
            self._tools = self._agent = None
            self._close_questions()
        self._unloading = asyncio.create_task(self._unload_later())
        self.history.finish(task_id, result)
        judge = bool(self.preferences.learn and self.learning and result.steps)
        if judge:
            self._unjudged = {task_id: (goal, result)}  # only the last one, only in memory
        self._tell(
            "finished", task_id=task_id, status=result.status, answer=result.answer, judge=judge
        )
        return result

    async def _get_model(self) -> ModelServer:
        """The same model stays loaded between tasks that follow each other."""
        if self._unloading:
            self._unloading.cancel()
        settings = self.preferences.agent()
        if self._model is not None and self._model_for != settings:
            await self._close_model()
        if self._model is None:
            self._model = ModelServer(
                settings.base_url, settings.model, context_length=settings.context_length,
                request_timeout=settings.request_timeout, load_timeout=settings.load_timeout,
                transport=self._transport,
            )
            self._model_for = settings
        return self._model

    async def _close_model(self) -> None:
        model, self._model = self._model, None
        if model is not None:
            await model.close()

    async def _unload_later(self) -> None:
        await asyncio.sleep(MODEL_IDLE_SECONDS)
        await self._close_model()

    async def _open(self, name: str) -> Any:
        """The open browser of a profile, or a new one."""
        for profile in self.manager.opened():
            if profile.name.lower() == name.lower():
                return profile
        try:
            return await self.manager.open(name, headless=self._headless)
        except ProfileError as error:
            raise MultiverseError(str(error)) from error

    def _step(self, task_id: int, step: Step) -> None:
        self.history.add_step(task_id, step)
        shown = {
            name: value for name, value in asdict(step).items() if name not in ("page", "history")
        }
        self._tell("step", task_id=task_id, **shown)

    # Control, for the app, voice and API alike

    def stop(self, reason: str = "You stopped it.") -> bool:
        if self.current is None and not self._reserved:
            return False
        self.stop_signal.stop(reason)  # this also takes back an open question
        return True

    def pause(self) -> None:
        if self._agent:
            self._agent.pause()
            self._tell("paused", task_id=self._task_id)

    def resume(self) -> None:
        if self._agent:
            self._agent.resume()
            self._tell("resumed", task_id=self._task_id)

    async def go_back(self) -> bool:
        return bool(self._tools and (await self._tools.run("go_back")).success)

    # Questions

    def questions(self) -> list[Question]:
        return list(self._questions.values())

    def answer(self, number: int, answer: bool | str | None) -> bool:
        """Answer a question. An approval needs True; anything else means no."""
        question = self._questions.pop(number, None)
        if question is None or question.answer.done():
            return False
        question.answer.set_result(answer is True if question.kind == "approval" else answer)
        self._tell("answered", id=number)
        return True

    def _close_questions(self) -> None:
        for number in list(self._questions):
            self.answer(number, None)

    async def _approve(self, request: ApprovalRequest) -> bool:
        question = Question(
            next(self._question_ids), self._task_id, "approval",
            f"{request.action} {request.target}", list(request.details), request.reason,
            request.page_url,
        )
        spoken = self.helper.approve(request) if self._speaks() else None
        return await self._first_answer(question, spoken) is True

    async def _ask(self, text: str) -> str | None:
        question = Question(next(self._question_ids), self._task_id, "question", text)
        spoken = self.helper.ask(text) if self._speaks() else None
        reply = await self._first_answer(question, spoken)
        return reply if isinstance(reply, str) else None

    def _speaks(self) -> bool:
        return self.helper is not None and self._source == "voice"

    async def _first_answer(self, question: Question, spoken: Awaitable[Any] | None) -> Any:
        """The answer from the screen or by voice, whichever comes first."""
        self._questions[question.id] = question
        self._tell("question", **question.to_dict())
        ways: set[asyncio.Future[Any]] = {question.answer}
        if spoken is not None:
            ways.add(asyncio.ensure_future(spoken))
        try:
            done, _ = await asyncio.wait(
                ways, timeout=QUESTION_SECONDS, return_when=asyncio.FIRST_COMPLETED
            )
            return next((way.result() for way in done if not way.cancelled()), None)
        finally:
            for way in ways:
                way.cancel()
            if self._questions.pop(question.id, None):
                self._tell("answered", id=question.id)

    # Learning

    def judge(self, task_id: int, correct: bool | None) -> bool:
        """The user's answer to "Was this correct?". None keeps nothing."""
        goal, result = self._unjudged.pop(task_id, ("", None))
        if result is None or correct is None or self.learning is None:
            return False
        self.learning.add(example_from_result(goal, result, correct))
        return True

    async def start_recording(self, goal: str, profile: str, url: str = "") -> None:
        """Watch the user do a task in the browser of a profile."""
        self._refuse_if_busy()
        if self.learning is None or not self.preferences.learn:
            raise MultiverseError("Learning is turned off.")
        if not goal.strip():
            raise ValueError("The goal is empty.")
        self._reserved = "A demonstration is being recorded. Finish it first."
        try:
            tools = Toolbox((await self._open(profile)).session)
            if url:
                page = await tools.run("open_url", {"url": url})
                if not page.success:
                    raise MultiverseError(page.error.message)
            recorder = Recorder(tools, goal)
            await recorder.start()
        except BaseException:
            self._reserved = ""
            raise
        self._recording = (recorder, tools)

    async def finish_recording(self, answer: str | None) -> int:
        """Keep the demonstration and return its number of steps. None throws it away."""
        if self._recording is None:
            raise MultiverseError("Nothing is being recorded.")
        (recorder, tools), self._recording = self._recording, None
        try:
            if answer is None:
                await recorder.cancel()
                return 0
            example = await recorder.finish(answer)
            if len(example.steps) < 2 and not answer.strip():
                raise MultiverseError("Nothing was done, so there is nothing to keep.")
            self.learning.add(example)
            return len(example.steps)
        finally:
            await tools.close()
            self._reserved = ""

    # New models

    async def compare_models(self, candidate: str, book: ReleaseBook) -> Decision:
        """Test a new model against the one in use. This takes many minutes."""
        self._refuse_if_busy()
        self._reserved = "Two models are being compared. Wait or stop it first."
        self.stop_signal.resume()
        await self._close_model()  # both models would not fit on the graphics card
        done = 0

        async def examine(model: str) -> Report:
            def finished(task: Any, good: bool, result: AgentResult) -> None:
                nonlocal done
                done += 1
                self._tell("compared", model=model, done=done, total=len(HELD_OUT) * 2, good=good)

            settings = replace(self.preferences.agent(), model=model)
            return await run_tasks(
                HELD_OUT, settings, stop=self.stop_signal, on_result=finished,
                transport=self._transport,
            )

        try:
            return await book.compare(self.preferences.model, candidate.strip(), examine)
        finally:
            self._reserved = ""

    async def close(self) -> None:
        if self._recording:
            await self.finish_recording(None)
        self.stop("The program is closing.")
        if self._running:
            await asyncio.gather(self._running, return_exceptions=True)
        if self._unloading:
            self._unloading.cancel()
        await self._close_model()


class VoiceBridge:
    """Shows the service to the voice assistant as if it were one agent."""

    def __init__(self, service: Service, profile: Callable[[], str]) -> None:
        self._service, self._profile = service, profile
        self.stop = service.stop_signal

    @property
    def is_paused(self) -> bool:
        return self._service.is_paused

    def pause(self) -> None:
        self._service.pause()

    def resume(self) -> None:
        self._service.resume()

    async def run(self, goal: str, arguments: Any = None) -> Any:
        """Both a goal for the agent and the one tool that voice uses directly."""
        if goal == "go_back":
            return _Outcome(await self._service.go_back())
        try:
            self._service.start(goal, self._profile(), "voice")
        except (MultiverseError, ValueError) as error:
            return AgentResult("error", str(error))
        return await self._service.wait()


@dataclass(frozen=True)
class _Outcome:
    success: bool
