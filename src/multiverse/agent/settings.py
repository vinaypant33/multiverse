"""Which model the agent uses and how long it may work."""

from __future__ import annotations

import os
from dataclasses import dataclass

from multiverse.models import is_this_computer


@dataclass(frozen=True)
class AgentSettings:
    """Any local model with tool calling works, on any OpenAI-compatible server."""

    base_url: str = "http://localhost:1234/v1"
    model: str = "qwen/qwen3-vl-8b"
    max_steps: int = 25
    max_seconds: float = 300.0  # without the time spent waiting for the user
    request_timeout: float = 90.0
    load_timeout: float = 120.0
    context_length: int = 8192

    def __post_init__(self) -> None:
        if not is_this_computer(self.base_url):
            raise ValueError("The model must run on this computer (localhost).")
        if self.max_steps < 1 or self.max_seconds <= 0:
            raise ValueError("The limits must be larger than zero.")

    @classmethod
    def from_environment(cls) -> AgentSettings:
        names = {"base_url": "MULTIVERSE_MODEL_URL", "model": "MULTIVERSE_MODEL"}
        return cls(**{key: os.environ[name] for key, name in names.items() if os.environ.get(name)})
