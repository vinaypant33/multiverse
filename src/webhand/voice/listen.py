from __future__ import annotations

import asyncio
import collections
import logging
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

import numpy as np

from webhand.errors import VoiceError
from webhand.voice.models import listening_model
from webhand.voice.settings import VoiceSettings

if TYPE_CHECKING:
    from numpy.typing import NDArray

logger = logging.getLogger(__name__)

RATE = 16000
BLOCK = 512
_SPEECH, _SILENCE = 0.5, 0.35
_CONTEXT_BLOCKS = 12
_KEPT_BEFORE = 10
_START_BLOCKS = 3
_SHORT_WINDOW, _LONG_WINDOW = 5.0, 20.0
_SHORT_SOUND = 2.4
_EXAMPLE = "Search for shoes. जूते खोजो। Cart mein daal do. रुको। Go back."


class Source(Protocol):
    async def read(self) -> NDArray[np.float32]: ...


class Microphone:
    def __init__(self, on_change: Callable[[bool], None] | None = None) -> None:
        self._on_change = on_change
        self._stream = None
        self._blocks: asyncio.Queue[NDArray[np.float32]] = asyncio.Queue(maxsize=400)

    @property
    def is_on(self) -> bool:
        return self._stream is not None

    def open(self) -> None:
        if self._stream is not None:
            return
        try:
            import sounddevice
        except (ImportError, OSError) as error:
            raise VoiceError("The microphone needs more packages: pip install \"webhand[voice]\"") from error
        loop = asyncio.get_running_loop()
        self._blocks = asyncio.Queue(maxsize=400)
        blocks = self._blocks

        def store(block: NDArray[np.float32]) -> None:
            if blocks.full():
                blocks.get_nowait()
            blocks.put_nowait(block)

        def received(data: NDArray[np.float32], *_: object) -> None:
            if not loop.is_closed():
                loop.call_soon_threadsafe(store, data[:, 0].copy())

        try:
            stream = sounddevice.InputStream(
                samplerate=RATE, blocksize=BLOCK, channels=1, dtype="float32", callback=received
            )
            stream.start()
        except sounddevice.PortAudioError as error:
            raise VoiceError("No microphone can be used. Check the Windows settings.") from error
        self._stream = stream
        if self._on_change:
            self._on_change(True)

    def close(self) -> None:
        if self._stream is not None:
            self._stream.close()
            self._stream = None
            if self._on_change:
                self._on_change(False)

    async def read(self) -> NDArray[np.float32]:
        return await self._blocks.get()


class SentenceEnd:
    def __init__(self, end_silence: float, max_seconds: float) -> None:
        self.set_silence(end_silence)
        self._max_blocks = round(max_seconds * RATE / BLOCK)
        self._voiced = self._quiet = self._length = 0
        self.started = False

    def set_silence(self, seconds: float) -> None:
        self._end_blocks = max(1, round(seconds * RATE / BLOCK))

    def feed(self, probability: float) -> bool:
        if not self.started:
            self._voiced = self._voiced + 1 if probability >= _SPEECH else 0
            self.started = self._voiced >= _START_BLOCKS
            return False
        self._length += 1
        self._quiet = self._quiet + 1 if probability < _SILENCE else 0
        return self._quiet >= self._end_blocks or self._length >= self._max_blocks


class SpeechDetector:
    def __init__(self) -> None:
        try:
            from faster_whisper.vad import get_vad_model
        except ImportError as error:
            raise VoiceError("Voice control needs more packages: pip install \"webhand[voice]\"") from error
        self._model = get_vad_model()
        self._recent: collections.deque[NDArray[np.float32]] = collections.deque(
            maxlen=_CONTEXT_BLOCKS
        )

    def reset(self) -> None:
        self._recent.clear()

    def probability(self, block: NDArray[np.float32]) -> float:
        self._recent.append(block)
        return float(np.asarray(self._model(np.concatenate(self._recent))).reshape(-1)[-1])


@dataclass(frozen=True)
class Heard:
    text: str
    language: str
    confident: bool
    seconds: float


class Recogniser:
    def __init__(self, settings: VoiceSettings) -> None:
        self._quick = _Model(settings.quick_size, settings.threads, _SHORT_WINDOW)
        self._thorough = (
            self._quick
            if settings.size == settings.quick_size
            else _Model(settings.size, settings.threads, _LONG_WINDOW)
        )

    async def recognise(self, audio: NDArray[np.float32]) -> Heard:
        short = len(audio) <= _SHORT_SOUND * RATE
        return await asyncio.to_thread(
            (self._quick if short else self._thorough).recognise, audio
        )


class _Model:
    def __init__(self, size: str, threads: int, window: float) -> None:
        self._window = window
        folder = listening_model(size)
        try:
            from faster_whisper import WhisperModel
            from faster_whisper.tokenizer import Tokenizer
        except ImportError as error:
            raise VoiceError("Voice control needs more packages: pip install \"webhand[voice]\"") from error
        self._model = WhisperModel(
            str(folder), device="cpu", compute_type="int8", cpu_threads=threads
        )
        self._tokenizers = {
            language: Tokenizer(self._model.hf_tokenizer, True, "transcribe", language)
            for language in ("hi", "en")
        }
        self._one_at_a_time = threading.Lock()

    def recognise(self, audio: NDArray[np.float32]) -> Heard:
        started = time.perf_counter()
        with self._one_at_a_time:
            features = self._model.feature_extractor(audio)
            seconds = min(30.0, max(self._window, len(audio) / RATE + 1))
            frames = min(3000, int(seconds * 100) // 2 * 2)
            encoded = self._model.encode(_fit(features, frames))
            language = self._language(encoded)
            words = self._tokenizers[language]
            prompt = self._model.get_prompt(
                words, words.encode(" " + _EXAMPLE), without_timestamps=True
            )
            answer = self._model.model.generate(
                encoded, [prompt], beam_size=3, max_length=min(448, len(prompt) + 30 + int(len(audio) / RATE * 14)),
                return_scores=True, return_no_speech_prob=True, suppress_blank=True,
                repetition_penalty=1.05,
            )[0]
        text = once(words.decode(answer.sequences_ids[0]).strip())
        sure = answer.scores[0] > -1.0 and answer.no_speech_prob < 0.6
        if normal_prompt(text):
            text, sure = "", False
        return Heard(text, language, sure, round(time.perf_counter() - started, 2))

    def _language(self, encoded: object) -> str:
        chances = dict(self._model.model.detect_language(encoded)[0])
        hindi = chances.get("<|hi|>", 0) + chances.get("<|ur|>", 0)
        return "hi" if hindi > chances.get("<|en|>", 0) else "en"


def _fit(features: NDArray[np.float32], frames: int) -> NDArray[np.float32]:
    missing = frames - features.shape[-1]
    return np.pad(features, ((0, 0), (0, missing))) if missing > 0 else features[:, :frames]


def once(text: str) -> str:
    sentences = re.findall(r"[^.!?।]+[.!?।]*", text)
    for length in range(1, len(sentences) // 2 + 1):
        first = [sentence.strip(" .!?।") for sentence in sentences[:length]]
        rest = [sentence.strip(" .!?।") for sentence in sentences]
        if all(part == first[place % length] for place, part in enumerate(rest[:-1])) and (
            first[(len(rest) - 1) % length].startswith(rest[-1])
        ):
            return "".join(sentences[:length]).strip()
    return text


def normal_prompt(text: str) -> bool:
    return len(text) > 12 and text.strip() in _EXAMPLE


class Listener:
    def __init__(self, source: Source, detector: SpeechDetector, settings: VoiceSettings) -> None:
        self._source, self._detector, self._settings = source, detector, settings

    async def sentence(
        self,
        wait_seconds: float | None = None,
        on_start: Callable[[], float | None] | None = None,
    ) -> NDArray[np.float32] | None:
        self._detector.reset()
        end = SentenceEnd(self._settings.end_silence, self._settings.max_seconds)
        kept: collections.deque[NDArray[np.float32]] = collections.deque(maxlen=_KEPT_BEFORE)
        spoken: list[NDArray[np.float32]] = []
        waited = 0.0
        while True:
            block = await self._source.read()
            over = end.feed(self._detector.probability(block))
            if not end.started:
                kept.append(block)
                waited += BLOCK / RATE
                if wait_seconds is not None and waited >= wait_seconds:
                    return None
                continue
            if not spoken:
                spoken.extend(kept)
                silence = on_start() if on_start else None
                if silence is not None:
                    end.set_silence(silence)
            spoken.append(block)
            if over:
                return np.concatenate(spoken)
