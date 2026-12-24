"""Settings for voice control. Everything runs on this computer."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class VoiceSettings:
    size: str = "turbo"  # recognises whole sentences: small, medium or turbo
    quick_size: str = "small"  # recognises short sounds such as "stop"
    push_to_talk: str = "Ctrl+Alt+Space"
    wake_word: str = ""  # for example "multiverse"; empty means off
    headset: bool = False  # True: any speech interrupts the voice, not only stop words
    save_audio: bool = False
    speak: bool = True
    hindi_voice: str = "hm_omega"
    english_voice: str = "af_heart"
    speed: float = 1.1
    threads: int = 8
    end_silence: float = 0.8  # seconds of silence that end a request
    max_seconds: float = 20.0  # longest request
    wait_seconds: float = 8.0  # how long to wait for the first word

    @classmethod
    def from_environment(cls) -> VoiceSettings:
        names = {
            "size": "MULTIVERSE_VOICE_SIZE",
            "push_to_talk": "MULTIVERSE_TALK_HOTKEY",
            "wake_word": "MULTIVERSE_WAKE_WORD",
        }
        return cls(**{key: os.environ[name] for key, name in names.items() if os.environ.get(name)})
