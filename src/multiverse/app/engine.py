"""Everything behind the window. It runs in its own thread, so the window never freezes.

The window calls run(); news arrives as Qt signals, which are safe between threads.
"""

from __future__ import annotations

import asyncio
import logging
import threading
from collections.abc import Callable, Coroutine
from dataclasses import replace
from typing import Any

import httpx
from PySide6.QtCore import QObject, Signal

from multiverse.api import ApiServer, read_token
from multiverse.config import data_dir
from multiverse.errors import MultiverseError
from multiverse.history import HistoryStore
from multiverse.learning import LearningStore
from multiverse.learning.dataset import Export, export
from multiverse.learning.release import Decision, ReleaseBook
from multiverse.preferences import Preferences
from multiverse.profiles import ProfileManager
from multiverse.service import Service, SpokenHelper, VoiceBridge

logger = logging.getLogger(__name__)

DEFAULT_PROFILE = "agent"


class Engine(QObject):
    event = Signal(str, dict)  # what the service does
    heard = Signal(str, str)  # who, text
    microphone = Signal(bool)
    review = Signal(str)  # recognised text that can be corrected now
    voice_state = Signal(str)  # off, loading, ready, listening
    problem = Signal(str)
    _finished = Signal(object, object, object)  # callback, result, error

    def __init__(
        self,
        preferences: Preferences,
        *,
        headless: bool = False,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        super().__init__()
        self.preferences = preferences
        self.profile = DEFAULT_PROFILE  # used for spoken tasks
        self.service: Service | None = None
        self.history = HistoryStore()
        self.learning = LearningStore()
        self.releases = ReleaseBook()
        self.manager = ProfileManager()
        self._options: dict[str, Any] = {"headless": headless, "transport": transport}
        self._api: ApiServer | None = None
        self._loop = asyncio.new_event_loop()
        self._ready = threading.Event()
        self._thread = threading.Thread(target=self._work, name="engine", daemon=True)
        self._finished.connect(self._deliver)
        # Voice
        self._assistant: Any = None
        self._hotkey: Any = None
        self._listening: asyncio.Task[None] | None = None
        self._pressed: asyncio.Event | None = None
        self._correction: asyncio.Future[str | None] | None = None
        self._stop_key: Any = None

    # The thread

    def start(self) -> None:
        self._thread.start()
        self._ready.wait(10)

    def _work(self) -> None:
        asyncio.set_event_loop(self._loop)
        self._loop.run_until_complete(self._begin())
        self._loop.run_forever()
        self._loop.close()

    async def _begin(self) -> None:
        self._pressed = asyncio.Event()
        self.service = Service(
            self.manager, self.history, self.preferences, learning=self.learning, **self._options
        )
        self.service.watch(self._watch)
        if DEFAULT_PROFILE not in {profile.name for profile in self.manager.list()}:
            self.manager.create(DEFAULT_PROFILE)
        self._ready.set()
        try:
            self._set_api()
        except MultiverseError as error:
            self.problem.emit(str(error))

    def run(
        self,
        work: Coroutine[Any, Any, Any],
        then: Callable[[Any], None] | None = None,
        failed: Callable[[str], None] | None = None,
    ) -> None:
        """Do something in the engine. then and failed are called in the window's thread."""

        async def guarded() -> None:
            try:
                result, error = await work, None
            except (MultiverseError, ValueError) as problem:
                result, error = None, str(problem)
            except Exception:
                logger.exception("Something failed unexpectedly.")
                result, error = None, "Something failed unexpectedly. Details are in the log."
            self._finished.emit((then, failed), result, error)

        asyncio.run_coroutine_threadsafe(guarded(), self._loop)

    def _deliver(self, callbacks: Any, result: Any, error: str | None) -> None:
        then, failed = callbacks
        if error is not None:
            (failed or self.problem.emit)(error)
        elif then:
            then(result)

    def close(self) -> None:
        """Stop the task, close the browsers and end the thread."""
        done = asyncio.run_coroutine_threadsafe(self._end(), self._loop)
        try:
            done.result(30)
        except Exception:
            logger.exception("Closing was not clean.")
        self._loop.call_soon_threadsafe(self._loop.stop)
        self._thread.join(5)
        self.history.close()
        self.learning.close()

    async def _end(self) -> None:
        await self.voice_off()
        if self._api:
            await asyncio.to_thread(self._api.close)
        await self.service.close()
        await self.manager.close_all()

    # Tasks

    def _watch(self, kind: str, data: dict[str, Any]) -> None:
        if kind == "started" and not self.preferences.use_vision:
            self._hold_stop_key()  # with vision, the emergency stop has its own hotkey
        elif kind == "finished" and self._stop_key:
            key, self._stop_key = self._stop_key, None
            key.stop()
        self.event.emit(kind, data)

    def _hold_stop_key(self) -> None:
        from multiverse.voice.hotkey import Hotkey

        key = Hotkey(
            self.preferences.stop_hotkey,
            lambda: self.service.stop_signal.stop("You pressed the stop hotkey."),
        )
        try:
            key.start()
            self._stop_key = key
        except MultiverseError as error:
            self.problem.emit(str(error))

    async def start_task(self, goal: str, profile: str, url: str) -> int:
        return self.service.start(goal, profile, "app", url)

    def stop_now(self) -> None:
        """Works at once, even if the engine is busy."""
        if self.service:
            self.service.stop_signal.stop("You stopped it.")
        self._loop.call_soon_threadsafe(self._quiet)

    def _quiet(self) -> None:
        if self._assistant:
            self._assistant.stop_now()

    async def pause(self) -> None:
        self.service.pause()

    async def resume(self) -> None:
        self.service.resume()

    async def answer(self, number: int, answer: bool | str | None) -> bool:
        return self.service.answer(number, answer)

    # Profiles

    async def profiles(self) -> list[Any]:
        return self.manager.list()

    async def create_profile(self, name: str, browser: str) -> None:
        self.manager.create(name, browser)

    async def open_profile(self, name: str) -> None:
        await self.manager.open(name, headless=self._options["headless"])

    async def close_profile(self, name: str) -> None:
        self._refuse_if_busy(name)
        await self.manager.close(name)

    async def delete_profile(self, name: str) -> None:
        self._refuse_if_busy(name)
        await self.manager.close(name)
        await self.manager.delete(name, confirm=True)

    def _refuse_if_busy(self, name: str) -> None:
        number = self.service.current
        if number is not None and self.history.get(number).profile.lower() == name.lower():
            raise MultiverseError("A task is running in this profile. Stop it first.")

    # Settings

    async def apply(self, preferences: Preferences) -> None:
        voice_was_on = self._assistant is not None
        voice_changed = preferences.voice() != self.preferences.voice()
        old, self.preferences = self.preferences, preferences
        self.service.preferences = preferences
        try:
            self._set_api()
        except MultiverseError:
            self.preferences = self.service.preferences = old
            raise
        preferences.save()
        if voice_was_on and voice_changed:
            await self.voice_off()
            await self.voice_on()

    def _set_api(self) -> None:
        wanted = self.preferences.api_port if self.preferences.api_enabled else None
        if (self._api.port if self._api else None) == wanted:
            return
        new = ApiServer(self.service, wanted, read_token()) if wanted else None
        if self._api:
            self._api.close()
        self._api = new
        if new:
            new.start()

    # Learning

    async def set_learning(self, on: bool) -> None:
        await self.apply(replace(self.preferences, learn=on))

    async def judge(self, task_id: int, correct: bool | None) -> bool:
        return self.service.judge(task_id, correct)

    async def record(self, goal: str, profile: str, url: str) -> None:
        await self.service.start_recording(goal, profile, url)

    async def finish_recording(self, answer: str | None) -> int:
        return await self.service.finish_recording(answer)

    async def export_training(self) -> Export:
        return export(self.learning.list(), data_dir() / "training")

    async def compare(self, candidate: str) -> Decision:
        """Use the new model from now on, but only if it is better."""
        old = self.preferences.model
        decision = await self.service.compare_models(candidate, self.releases)
        if decision.switch and self.preferences.model == old:
            await self.apply(replace(self.preferences, model=decision.candidate))
            self.releases.switched(old)
        return decision

    async def roll_back(self) -> None:
        previous = self.releases.previous
        if previous is None:
            raise MultiverseError("There is no earlier model.")
        await self.apply(replace(self.preferences, model=previous))
        self.releases.rolled_back()

    # Voice

    async def voice_on(self) -> None:
        if self._assistant:
            return
        self.voice_state.emit("loading")
        try:
            await self._load_voice()
        except (MultiverseError, ImportError) as error:
            self.voice_state.emit("off")
            if isinstance(error, ImportError):
                raise MultiverseError(
                    'Voice needs extra packages: pip install -e ".[voice]"'
                ) from error
            raise
        self._listening = asyncio.create_task(self._listen())
        self.voice_state.emit("ready")

    async def _load_voice(self) -> None:
        from multiverse.voice.assistant import VoiceAssistant
        from multiverse.voice.hotkey import Hotkey
        from multiverse.voice.listen import Listener, Microphone, Recogniser, SpeechDetector
        from multiverse.voice.speak import Speaker

        settings = self.preferences.voice()
        ears, speaker, detector = await asyncio.gather(
            asyncio.to_thread(Recogniser, settings),
            asyncio.to_thread(Speaker, settings),
            asyncio.to_thread(SpeechDetector),
        )
        hotkey = Hotkey(settings.push_to_talk, self.talk)
        hotkey.start()
        microphone = Microphone(self.microphone.emit)
        assistant = VoiceAssistant(
            settings, microphone, Listener(microphone, detector, settings), ears, speaker,
            review=self._show_text, on_text=self.heard.emit,
        )
        bridge = VoiceBridge(self.service, lambda: self.profile)
        assistant.connect(bridge, bridge)
        self.service.helper = SpokenHelper(assistant.approve, assistant.ask)
        self._assistant, self._hotkey = assistant, hotkey

    async def voice_off(self) -> None:
        if self._assistant is None:
            return
        self._assistant.stop_now()
        if self._listening:
            self._listening.cancel()
            await asyncio.gather(self._listening, return_exceptions=True)
        await asyncio.to_thread(self._hotkey.stop)
        self.service.helper = self._assistant = self._hotkey = self._listening = None
        self.voice_state.emit("off")

    def talk(self) -> None:
        """Push-to-talk. May be called from any thread."""
        self._loop.call_soon_threadsafe(self._pressed.set)

    async def _listen(self) -> None:
        """Wait for the hotkey, or also for the wake word if one is set."""
        while True:
            self._pressed.clear()
            waiting = [asyncio.create_task(self._pressed.wait())]
            if self.preferences.wake_word:
                waiting.append(asyncio.create_task(self._assistant.wait_for_wake_word()))
            try:
                while not waiting[-1].done():
                    await asyncio.wait(waiting, return_when=asyncio.FIRST_COMPLETED)
                    if self._pressed.is_set() and not self._assistant.is_working:
                        break
                    if self._pressed.is_set():  # a task is running and already hears the user
                        self._pressed.clear()
                        waiting[0] = asyncio.create_task(self._pressed.wait())
                talk = self._pressed.is_set()
            finally:
                for task in waiting:
                    task.cancel()
                results = await asyncio.gather(*waiting, return_exceptions=True)
            for result in results:
                if isinstance(result, MultiverseError):
                    self.problem.emit(str(result))
                    await asyncio.sleep(2)
            if talk:
                self.voice_state.emit("listening")
                try:
                    await self._assistant.talk()
                except MultiverseError as error:
                    self.problem.emit(str(error))
                except Exception:
                    logger.exception("Voice control failed.")
                    self.problem.emit("Voice control failed. Please try again.")
                self.voice_state.emit("ready")

    async def _show_text(self, text: str) -> str | None:
        """The window shows the text. The user may correct or cancel it."""
        self._correction = asyncio.get_running_loop().create_future()
        self.review.emit(text)
        try:
            return await self._correction
        finally:
            self._correction = None

    async def corrected(self, text: str | None) -> None:
        if self._correction and not self._correction.done():
            self._correction.set_result(text)
