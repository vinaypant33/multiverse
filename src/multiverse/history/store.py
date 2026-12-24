"""Past tasks in one SQLite file on this computer."""

from __future__ import annotations

import sqlite3
import threading
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from multiverse.agent import AgentResult, Step
from multiverse.config import data_dir
from multiverse.privacy import hide_secrets

_TABLES = """
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT, source TEXT NOT NULL, profile TEXT NOT NULL,
    goal TEXT NOT NULL, status TEXT NOT NULL, answer TEXT NOT NULL DEFAULT '',
    started TEXT NOT NULL, seconds REAL NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS steps (
    task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE, number INTEGER NOT NULL,
    tool TEXT NOT NULL, note TEXT NOT NULL, outcome TEXT NOT NULL, success INTEGER NOT NULL,
    method TEXT NOT NULL, seconds REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS steps_of_task ON steps(task_id);
"""


@dataclass(frozen=True)
class TaskRecord:
    id: int
    source: str
    profile: str
    goal: str
    status: str  # "running" or a status of AgentResult
    answer: str
    started: str
    seconds: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class HistoryStore:
    """May be used from several threads."""

    def __init__(self, file: Path | None = None) -> None:
        file = file or data_dir() / "history.sqlite3"
        file.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(file, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        with self._lock, self._db:
            self._db.execute("PRAGMA foreign_keys = ON")
            self._db.executescript(_TABLES)
            # Tasks that were running when the program ended.
            self._db.execute("UPDATE tasks SET status = 'interrupted' WHERE status = 'running'")

    def start(self, source: str, profile: str, goal: str) -> int:
        with self._lock, self._db:
            return self._db.execute(
                "INSERT INTO tasks (source, profile, goal, status, started) VALUES (?, ?, ?, ?, ?)",
                (source, profile, hide_secrets(goal), "running",
                 datetime.now().isoformat(" ", "seconds")),
            ).lastrowid

    def add_step(self, task_id: int, step: Step) -> None:
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO steps VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (task_id, step.number, step.tool, hide_secrets(step.note),
                 hide_secrets(step.outcome), step.success, step.method_used, step.duration),
            )

    def finish(self, task_id: int, result: AgentResult) -> None:
        with self._lock, self._db:
            self._db.execute(
                "UPDATE tasks SET status = ?, answer = ?, seconds = ? WHERE id = ?",
                (result.status, hide_secrets(result.answer), result.seconds, task_id),
            )

    def get(self, task_id: int) -> TaskRecord | None:
        with self._lock:
            row = self._db.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        return TaskRecord(**row) if row else None

    def list(self, limit: int = 100) -> list[TaskRecord]:
        with self._lock:
            rows = self._db.execute(
                "SELECT * FROM tasks ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [TaskRecord(**row) for row in rows]

    def steps(self, task_id: int) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._db.execute(
                "SELECT * FROM steps WHERE task_id = ? ORDER BY number", (task_id,)
            ).fetchall()
        return [dict(row) for row in rows]

    def delete(self, task_id: int | None = None) -> None:
        """Delete one task, or all of them."""
        with self._lock, self._db:
            if task_id is None:
                self._db.execute("DELETE FROM tasks")
            else:
                self._db.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
        with self._lock:
            self._db.execute("VACUUM")  # really remove the data from the file

    def close(self) -> None:
        with self._lock:
            self._db.close()
