"""Where Multiverse keeps its data."""

from __future__ import annotations

import os
from pathlib import Path


def data_dir() -> Path:
    """The data folder, outside any project. MULTIVERSE_HOME overrides it."""
    override = os.environ.get("MULTIVERSE_HOME")
    return Path(override).expanduser() if override else Path.home() / ".multiverse"
