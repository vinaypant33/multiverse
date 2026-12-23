"""Settings for the vision model and for real mouse control."""

from __future__ import annotations

import os
from dataclasses import dataclass
from ipaddress import ip_address
from urllib.parse import urlsplit


@dataclass(frozen=True)
class VisionSettings:
    base_url: str = "http://localhost:1234/v1"
    model: str = "qwen/qwen3-vl-8b"
    stop_hotkey: str = "Ctrl+Alt+Q"
    request_timeout: float = 90.0
    load_timeout: float = 120.0
    context_length: int = 4096

    def __post_init__(self) -> None:
        if not _is_this_computer(self.base_url):
            raise ValueError("The vision model must run on this computer (localhost).")

    @classmethod
    def from_environment(cls) -> VisionSettings:
        names = {
            "base_url": "MULTIVERSE_VISION_URL",
            "model": "MULTIVERSE_VISION_MODEL",
            "stop_hotkey": "MULTIVERSE_STOP_HOTKEY",
        }
        return cls(**{key: os.environ[name] for key, name in names.items() if os.environ.get(name)})


def _is_this_computer(url: str) -> bool:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return False
    if parts.hostname == "localhost":
        return True
    try:
        return ip_address(parts.hostname).is_loopback
    except ValueError:
        return False
