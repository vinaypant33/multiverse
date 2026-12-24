"""Talk to the agent: listen, understand, act, answer.

The microphone is open while the user talks to it and while a task runs. During
a task only fixed words such as "stop" and answers to a question count.
"""

from __future__ import annotations

import asyncio
import logging
import time
import wave
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Protocol

import numpy as np

from multiverse.agent import Agent, AgentResult
from multiverse.config import data_dir
from multiverse.errors import VoiceError
from multiverse.safety import ApprovalRequest
from multiverse.tools import Toolbox
from multiverse.voice.listen import RATE, Heard, Listener
from multiverse.voice.settings import VoiceSettings
from multiverse.voice.speak import Voice
from multiverse.voice.words import (
    Control, contains_secret, control_word, is_echo, is_hindi, normal, yes_or_no,
)

if TYPE_CHECKING:
    from numpy.typing import NDArray

logger = logging.getLogger(__name__)

_ANSWER_SECONDS = 60.0
_QUICK_SILENCE = 0.4  # during a task a short word must be recognised quickly
_TEXT = {
    "start": ("Okay, I am on it.", "ठीक है, शुरू करता हूँ।"),
    "stopped": ("Stopped.", "रुक गया।"),
    "paused": ("Paused. Say continue.", "रुका हुआ हूँ। आगे बढ़ने के लिए बोलिए, जारी रखो।"),
    "resumed": ("Continuing.", "आगे बढ़ रहा हूँ।"),
    "back": ("I went back one page.", "एक पेज पीछे गया।"),
    "no_back": ("I cannot go back.", "पीछे नहीं जा सकता।"),
    "nothing": ("Nothing is running.", "अभी कुछ नहीं चल रहा।"),
    "unclear": ("Sorry, what should I do?", "माफ़ कीजिए, क्या करना है?"),
    "busy": ("I am still working. Say stop first.", "काम चल रहा है। पहले रुको बोलिए।"),
    "secret": (
        "Please never say passwords or codes. Type them in the browser yourself.",
        "कृपया पासवर्ड या कोड कभी न बोलें। उन्हें ब्राउज़र में खुद टाइप करें।",
    ),
    "approve": ("Should I do this? Say yes or no.", "क्या मैं यह करूँ? हाँ या नहीं बोलिए।"),
    "refused": ("Okay, I will not do it.", "ठीक है, नहीं करूँगा।"),
    "not_done": ("That did not work.", "यह नहीं हो पाया।"),
    "done": ("Done.", "हो गया।"),
}


class Ears(Protocol):
    """Turns sound into text. The real one is Recogniser."""

    async def recognise(self, audio: NDArray[np.float32]) -> Heard: ...


class Mic(Protocol):
    def open(self) -> None: ...

    def close(self) -> None: ...


class VoiceAssistant:
    """review shows the recognised text and returns it, corrected if needed.

    on_text(who, text) is told everything that is heard or said, never secrets.
    """

    def __init__(
        self,
        settings: VoiceSettings,
        mic: Mic,
        listener: Listener,
        ears: Ears,
        voice: Voice,
        *,
        review: Callable[[str], Awaitable[str | None]] | None = None,
        on_text: Callable[[str, str], None] | None = None,
    ) -> None:
        self._settings, self._mic, self._listener = settings, mic, listener
        self._ears, self._voice = ears, voice
        self._review, self._on_text = review, on_text
        self._agent: Agent | None = None
        self._tools: Toolbox | None = None
        self._work: asyncio.Task[AgentResult] | None = None
        self._question: asyncio.Future[str] | None = None
        self._asked_before: asyncio.Future[str] | None = None
        self._held = False  # the agent waits until a sentence is understood
        self._hindi = False
        self._last_said = ""
        self._background: set[asyncio.Task[None]] = set()

    def connect(self, agent: Agent, tools: Toolbox) -> None:
        """The agent needs approve and ask of this object, so it is added later."""
        self._agent, self._tools = agent, tools

    @property
    def is_working(self) -> bool:
        return self._work is not None and not self._work.done()

    # Speaking

    async def say(self, text: str) -> None:
        self._last_said = text
        if self._on_text:
            self._on_text("app", text)
        if self._settings.speak:
            await self._voice.say(text)

    async def _say(self, name: str) -> None:
        await self.say(_TEXT[name][self._hindi])

    def _say_soon(self, name: str) -> None:
        """Speak without making the user or the task wait."""
        task = asyncio.create_task(self._say(name))
        self._background.add(task)
        task.add_done_callback(self._background.discard)

    # Listening

    async def _hear(self, wait_seconds: float | None) -> Heard | None:
        """One sentence from the user. Echoes of the own voice are dropped."""
        spoken_over = ""

        def started() -> float | None:
            nonlocal spoken_over
            # Only a question that was already open can be answered by this sentence.
            self._asked_before = self._question
            if self._voice.is_speaking:
                spoken_over = self._voice.spoken
                if self._settings.headset:
                    self._voice.stop()
            elif self.is_working and self._agent and not self._agent.is_paused:
                # Hold still at the first sound. It may be a stop.
                self._agent.pause()
                self._held = True
            quick = self.is_working and self._question is None
            return _QUICK_SILENCE if quick else None

        audio = await self._listener.sentence(wait_seconds, started)
        if audio is None:
            return None
        heard = await self._ears.recognise(audio)
        word = control_word(heard.text)
        if spoken_over:
            if is_echo(heard.text, spoken_over):
                return Heard("", heard.language, False, heard.seconds)
            if word is None and not self._settings.headset:
                return Heard("", heard.language, False, heard.seconds)
            self._voice.stop()
        if self._settings.save_audio and not contains_secret(heard.text):
            await asyncio.to_thread(_save, audio)
        return heard

    async def talk(self) -> AgentResult | None:
        """One request, after push-to-talk. Returns the result of the task."""
        self._voice.stop()
        if self.is_working:
            return None  # the microphone already listens during a task
        self._mic.open()
        try:
            for _ in range(2):
                heard = await self._hear(self._settings.wait_seconds)
                if heard is None:
                    return None
                if heard.text:
                    self._hindi = is_hindi(heard.text)
                if heard.text and (heard.confident or control_word(heard.text)):
                    return await self.handle(heard.text)
                await self._say("unclear")
            return None
        finally:
            self._mic.close()

    async def wait_for_wake_word(self) -> AgentResult | None:
        """Only used if a wake word is set. The rest of the sentence is the request."""
        if not self._settings.wake_word:
            raise VoiceError("No wake word is set.")
        wake = normal(self._settings.wake_word)
        self._mic.open()
        try:
            while True:
                heard = await self._hear(None)
                words = normal(heard.text) if heard else ""
                if words == wake:
                    return await self.talk()
                if words.startswith(wake + " "):
                    count = len(wake.split())
                    self._hindi = is_hindi(heard.text)
                    return await self.handle(" ".join(heard.text.split()[count:]))
        finally:
            self._mic.close()

    # Understanding

    async def handle(self, text: str) -> AgentResult | None:
        """Do what a sentence says. Also used for typed corrections."""
        if contains_secret(text):
            await self._say("secret")
            return None
        if self._on_text:
            self._on_text("user", text)
        word = control_word(text)
        if word:
            await self._control(word)
            return None
        if self.is_working:
            await self._say("busy")
            return None
        if self._review:
            corrected = await self._review(text)
            if not corrected or not corrected.strip():
                return None
            text = corrected.strip()
        return await self._run(text)

    async def _control(self, word: Control) -> None:
        agent, tools = self._connected()
        if word == "stop":
            self.stop_now()
            await self._say("stopped" if self.is_working else "nothing")
        elif word == "repeat":
            if self._last_said:
                await self.say(self._last_said)
        elif word == "back":
            outcome = await tools.run("go_back")
            await self._say("back" if outcome.success else "no_back")
        elif not self.is_working:
            await self._say("nothing")
        elif word == "pause":
            agent.pause()
            await self._say("paused")
        else:
            agent.resume()
            await self._say("resumed")

    def stop_now(self) -> None:
        """Silence and halt at once. No language model is asked."""
        self._voice.stop()
        if self._question and not self._question.done():
            self._question.cancel()
        if self.is_working:
            self._connected()[1].stop.stop("You said stop.")

    def _connected(self) -> tuple[Agent, Toolbox]:
        if self._agent is None or self._tools is None:
            raise VoiceError("The voice assistant is not connected to an agent.")
        return self._agent, self._tools

    async def _run(self, goal: str) -> AgentResult:
        agent, tools = self._connected()
        tools.stop.resume()
        self._mic.open()
        self._work = asyncio.create_task(agent.run(goal))
        self._say_soon("start")
        watcher = asyncio.create_task(self._watch())
        try:
            result = await self._work
        finally:
            watcher.cancel()
            await asyncio.gather(watcher, return_exceptions=True)
            self._work = None
        if result.status == "stopped":
            return result  # "stopped" has been said already
        if result.status == "not_approved":
            await self._say("refused")
        else:
            opening = "" if result.success else _TEXT["not_done"][self._hindi] + " "
            await self.say(opening + (result.answer or _TEXT["done"][self._hindi]))
        return result

    async def _watch(self) -> None:
        """While a task runs: fixed words, and answers to an open question."""
        while True:
            heard = await self._hear(None)
            word = control_word(heard.text) if heard else None
            if self._held:
                self._held = False
                if word not in ("stop", "pause"):
                    self._connected()[0].resume()
            if heard is None or not heard.text:
                continue
            if self._question is not None and not self._question.done() and word is None:
                if self._question is self._asked_before:
                    self._question.set_result(heard.text)
                continue
            if word:
                if self._on_text:
                    self._on_text("user", heard.text)
                if word == "stop":
                    self.stop_now()
                    self._say_soon("stopped")
                else:
                    await self._control(word)

    # Questions of the agent

    async def approve(self, request: ApprovalRequest) -> bool:
        """Read out the details. Only a clear yes counts."""
        details = ". ".join(request.details)
        await self.say(f"{request.action} {request.target}. {details}")
        await self._say("approve")
        answer = await self._answer()
        allowed = answer is not None and yes_or_no(answer) is True
        if self._on_text and answer is not None:
            self._on_text("user", answer)
        return allowed

    async def ask(self, question: str) -> str | None:
        await self.say(question)
        answer = await self._answer()
        if answer is None:
            return None
        if contains_secret(answer):
            await self._say("secret")
            return None
        if self._on_text:
            self._on_text("user", answer)
        return answer

    async def _answer(self) -> str | None:
        """The next sentence that starts after the app has finished speaking."""
        self._question = asyncio.get_running_loop().create_future()
        try:
            async with asyncio.timeout(_ANSWER_SECONDS):
                return await self._question
        except (TimeoutError, asyncio.CancelledError):
            current = asyncio.current_task()
            if current is not None and current.cancelling():
                raise
            return None
        finally:
            self._question = None


def _save(audio: NDArray[np.float32]) -> None:
    folder = data_dir() / "recordings"
    folder.mkdir(parents=True, exist_ok=True)
    with wave.open(str(folder / f"{time.time_ns()}.wav"), "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(RATE)
        file.writeframes((np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())
