"""The speech models: where they are kept, and the one time they are downloaded.

    python -m multiverse.voice.models small turbo

After this, voice control works without the internet.
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path

import httpx

from multiverse.config import data_dir
from multiverse.errors import VoiceError

_HUB = "https://huggingface.co"
_KOKORO = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0"
_LISTENING = {
    "small": "Systran/faster-whisper-small",
    "medium": "Systran/faster-whisper-medium",
    "turbo": "deepdml/faster-whisper-large-v3-turbo-ct2",
}
_NEEDED = ("config.json", "model.bin", "tokenizer.json", "vocabulary", "preprocessor_config.json")


@dataclass(frozen=True)
class Download:
    url: str
    target: Path
    size: int


def models_dir() -> Path:
    return data_dir() / "models"


def listening_model(size: str) -> Path:
    """The folder of a downloaded speech recognition model."""
    if size not in _LISTENING:
        raise VoiceError(f"Unknown size '{size}'. Choose from: {', '.join(_LISTENING)}.")
    folder = models_dir() / f"whisper-{size}"
    if not (folder / "model.bin").is_file():
        raise VoiceError(
            f"The speech model is missing. Run: python -m multiverse.voice.models {size}"
        )
    return folder


def speaking_model() -> tuple[Path, Path]:
    model, voices = models_dir() / "kokoro-v1.0.onnx", models_dir() / "voices-v1.0.bin"
    if not (model.is_file() and voices.is_file()):
        raise VoiceError("The voice is missing. Run: python -m multiverse.voice.models small")
    return model, voices


def _plan(sizes: list[str], http: httpx.Client) -> list[Download]:
    wanted = [
        Download(f"{_KOKORO}/kokoro-v1.0.onnx", models_dir() / "kokoro-v1.0.onnx", 0),
        Download(f"{_KOKORO}/voices-v1.0.bin", models_dir() / "voices-v1.0.bin", 0),
    ]
    for size in sizes:
        repository = _LISTENING[size]
        listing = http.get(f"{_HUB}/api/models/{repository}/tree/main")
        listing.raise_for_status()
        wanted += [
            Download(
                f"{_HUB}/{repository}/resolve/main/{item['path']}",
                models_dir() / f"whisper-{size}" / item["path"],
                item["size"],
            )
            for item in listing.json()
            if item["type"] == "file" and item["path"].startswith(_NEEDED)
        ]
    return wanted


def _fetch(item: Download, http: httpx.Client) -> None:
    if item.target.is_file() and (not item.size or item.target.stat().st_size == item.size):
        print(f"already there: {item.target.name}")
        return
    item.target.parent.mkdir(parents=True, exist_ok=True)
    part = item.target.with_name(item.target.name + ".part")
    received = 0
    with http.stream("GET", item.url) as response, part.open("wb") as file:
        response.raise_for_status()
        expected = item.size or int(response.headers.get("Content-Length", 0))
        for block in response.iter_bytes(1 << 20):
            file.write(block)
            received += len(block)
    if expected and received != expected:
        part.unlink()
        raise VoiceError(f"The download of {item.target.name} is incomplete. Try again.")
    part.replace(item.target)
    print(f"downloaded: {item.target.parent.name}/{item.target.name} ({received / 1e6:.0f} MB)")


def main() -> None:
    parser = argparse.ArgumentParser(description="Download the speech models.")
    parser.add_argument("sizes", nargs="+", choices=list(_LISTENING))
    sizes = parser.parse_args().sizes
    try:
        with httpx.Client(follow_redirects=True, timeout=60) as http:
            for item in _plan(sizes, http):
                _fetch(item, http)
    except (httpx.HTTPError, VoiceError) as error:
        sys.exit(f"The download failed: {error}")


if __name__ == "__main__":
    main()
