"""Speaks Hindi and English with Kokoro, and can be interrupted at any time."""

from __future__ import annotations

import asyncio
import logging
import re
import threading
from typing import Protocol

from multiverse.errors import VoiceError
from multiverse.voice.models import speaking_model
from multiverse.voice.settings import VoiceSettings
from multiverse.voice.words import is_hindi

logger = logging.getLogger(__name__)

_LIMIT = 400  # a short update, never a lecture
_BLOCK = 2048


class Voice(Protocol):
    spoken: str
    is_speaking: bool

    async def say(self, text: str) -> None: ...

    def stop(self) -> None: ...


class Speaker:
    def __init__(self, settings: VoiceSettings) -> None:
        model, voices = speaking_model()
        try:
            from kokoro_onnx import Kokoro
        except ImportError as error:
            raise VoiceError("Voice control needs the voice packages of Multiverse.") from error
        self._settings = settings
        self._kokoro = Kokoro(str(model), str(voices))
        self._stop = threading.Event()
        self._turn = asyncio.Lock()
        self.spoken = ""  # what is being said, to recognise the own voice
        self.is_speaking = False

    def sound(self, text: str) -> tuple[object, int]:
        """The samples and sample rate of a text."""
        hindi = is_hindi(text)
        return self._kokoro.create(
            text,
            voice=self._settings.hindi_voice if hindi else self._settings.english_voice,
            speed=self._settings.speed,
            lang="hi" if hindi else "en-us",
        )

    async def say(self, text: str) -> None:
        text = readable(text)
        if not text:
            return
        async with self._turn:
            self._stop.clear()
            self.spoken, self.is_speaking = text, True
            try:
                await asyncio.to_thread(self._play, text)
            finally:
                self.is_speaking = False

    def stop(self) -> None:
        self._stop.set()

    def _play(self, text: str) -> None:
        import sounddevice

        # Sentence by sentence, so that the first words come quickly.
        for sentence in re.split(r"(?<=[.!?।])\s+", text):
            if self._stop.is_set():
                return
            samples, rate = self.sound(sentence)
            try:
                with sounddevice.OutputStream(
                    samplerate=rate, channels=1, dtype="float32"
                ) as output:
                    for start in range(0, len(samples), _BLOCK):
                        if self._stop.is_set():
                            output.abort()
                            return
                        output.write(samples[start : start + _BLOCK].reshape(-1, 1))
            except sounddevice.PortAudioError as error:
                raise VoiceError("No loudspeaker can be used.") from error


def readable(text: str) -> str:
    """Leave out what nobody wants to hear, such as web addresses."""
    text = re.sub(r"https?://\S+", "", text)
    text = " ".join(re.sub(r"[*_`#<>|\[\]{}]", " ", text).split())
    if len(text) > _LIMIT:
        text = text[:_LIMIT].rsplit(" ", 1)[0] + "."
    return text
