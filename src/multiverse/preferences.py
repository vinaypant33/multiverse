"""The user's settings, kept as one small JSON file."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from multiverse.agent import AgentSettings
from multiverse.config import data_dir
from multiverse.vision import VisionSettings
from multiverse.vision.guard import parse_hotkey
from multiverse.voice import VoiceSettings


@dataclass(frozen=True)
class Preferences:
    model_url: str = "http://localhost:1234/v1"
    model: str = "qwen/qwen3-vl-8b"
    max_steps: int = 25
    max_seconds: int = 300
    use_vision: bool = True  # the real mouse, if a normal click fails
    stop_hotkey: str = "Ctrl+Alt+Q"
    push_to_talk: str = "Ctrl+Alt+Space"
    wake_word: str = ""
    speak: bool = True
    headset: bool = False
    save_audio: bool = False
    api_enabled: bool = False
    api_port: int = 18230
    learn: bool = False  # keep examples for the learning system

    def __post_init__(self) -> None:
        self.agent()  # checks the address and the limits
        parse_hotkey(self.stop_hotkey)
        parse_hotkey(self.push_to_talk)
        if parse_hotkey(self.stop_hotkey) == parse_hotkey(self.push_to_talk):
            raise ValueError("The two hotkeys must be different.")
        if not 1024 <= self.api_port <= 65535:
            raise ValueError("The port must be between 1024 and 65535.")

    def agent(self) -> AgentSettings:
        return AgentSettings(
            base_url=self.model_url, model=self.model, max_steps=self.max_steps,
            max_seconds=self.max_seconds,
        )

    def vision(self) -> VisionSettings:
        return VisionSettings(
            base_url=self.model_url, model=self.model, stop_hotkey=self.stop_hotkey
        )

    def voice(self) -> VoiceSettings:
        return VoiceSettings(
            push_to_talk=self.push_to_talk, wake_word=self.wake_word, speak=self.speak,
            headset=self.headset, save_audio=self.save_audio,
        )

    @classmethod
    def load(cls, file: Path | None = None) -> Preferences:
        """Unknown or broken entries fall back to the defaults."""
        try:
            stored = json.loads((file or _file()).read_text("utf-8"))
            known = {field.name: type(field.default) for field in fields(cls)}
            return cls(**{
                name: value for name, value in stored.items()
                if name in known and type(value) is known[name]
            })
        except (OSError, ValueError, AttributeError):
            return cls()

    def save(self, file: Path | None = None) -> None:
        file = file or _file()
        file.parent.mkdir(parents=True, exist_ok=True)
        part = file.with_suffix(".part")
        part.write_text(json.dumps(asdict(self), indent=2, ensure_ascii=False), "utf-8")
        part.replace(file)


def _file() -> Path:
    return data_dir() / "settings.json"
