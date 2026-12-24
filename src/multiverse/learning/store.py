"""Examples to learn from, in their own file on this computer.

Nothing is kept unless learning is turned on and the user has judged the task.
Passwords, card numbers, email addresses and phone numbers are masked first.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from multiverse.agent import AgentResult
from multiverse.config import data_dir
from multiverse.privacy import hide_personal

_TABLE = """
CREATE TABLE IF NOT EXISTS examples (
    id INTEGER PRIMARY KEY AUTOINCREMENT, created TEXT NOT NULL, kind TEXT NOT NULL,
    goal TEXT NOT NULL, status TEXT NOT NULL, correct INTEGER NOT NULL, steps TEXT NOT NULL
)
"""


@dataclass(frozen=True)
class Example:
    """Each step has: page, history, note, tool, arguments, outcome, success."""

    goal: str
    kind: str  # "task" or "demonstration"
    status: str
    correct: bool
    steps: list[dict[str, Any]] = field(default_factory=list)
    id: int = 0
    created: str = ""


def example_from_result(goal: str, result: AgentResult, correct: bool) -> Example:
    steps = [
        {
            "page": step.page, "history": list(step.history), "note": step.note,
            "tool": step.tool, "arguments": step.arguments, "outcome": step.outcome,
            "success": step.success,
        }
        for step in result.steps
    ]
    return Example(goal, "task", result.status, correct, steps)


def mask(value: Any) -> Any:
    if isinstance(value, str):
        return hide_personal(value)
    if isinstance(value, dict):
        return {key: mask(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [mask(item) for item in value]
    return value


class LearningStore:
    def __init__(self, file: Path | None = None) -> None:
        file = file or data_dir() / "learning.sqlite3"
        file.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(file, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        with self._lock, self._db:
            self._db.execute(_TABLE)

    def add(self, example: Example) -> int:
        with self._lock, self._db:
            return self._db.execute(
                "INSERT INTO examples (created, kind, goal, status, correct, steps)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (datetime.now().isoformat(" ", "seconds"), example.kind, mask(example.goal),
                 example.status, example.correct,
                 json.dumps(mask(example.steps), ensure_ascii=False)),
            ).lastrowid

    def list(self) -> list[Example]:
        with self._lock:
            rows = self._db.execute("SELECT * FROM examples ORDER BY id DESC").fetchall()
        return [_example(row) for row in rows]

    def get(self, number: int) -> Example | None:
        with self._lock:
            row = self._db.execute("SELECT * FROM examples WHERE id = ?", (number,)).fetchone()
        return _example(row) if row else None

    def delete(self, numbers: Iterable[int] | None = None) -> None:
        """Delete some examples, or all of them, also from the file itself."""
        with self._lock:
            with self._db:
                if numbers is None:
                    self._db.execute("DELETE FROM examples")
                else:
                    self._db.executemany(
                        "DELETE FROM examples WHERE id = ?", [(number,) for number in numbers]
                    )
            self._db.execute("VACUUM")

    def close(self) -> None:
        with self._lock:
            self._db.close()


def _example(row: sqlite3.Row) -> Example:
    values = dict(row)
    return Example(
        **{**values, "correct": bool(values["correct"]), "steps": json.loads(values["steps"])}
    )
