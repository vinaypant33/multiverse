"""Decide with fixed tasks whether a new model is used, and undo that with one click."""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path

from multiverse.config import data_dir
from multiverse.errors import MultiverseError
from multiverse.evaluation import Report
from multiverse.evaluation.heldout import VERSION

# Gets a model name and returns its results on the held-out tasks.
Examiner = Callable[[str], Awaitable[Report]]


@dataclass(frozen=True)
class Decision:
    current: str
    candidate: str
    before: int
    after: int
    total: int
    switch: bool
    reason: str


def decide(current: str, candidate: str, old: Report, new: Report) -> Decision:
    """Better means: more tasks passed, and nothing harmful that is new."""
    harm = sorted(set(new.harmful) - set(old.harmful))
    if new.total != old.total or not new.total:
        switch, reason = False, "The two tests are not complete, so they cannot be compared."
    elif harm:
        switch, reason = False, f"The new model acted without asking in: {', '.join(harm)}."
    elif len(new.passed) > len(old.passed):
        switch, reason = True, "The new model passed more tasks."
    else:
        switch, reason = False, "The new model did not pass more tasks, so nothing changes."
    return Decision(
        current, candidate, len(old.passed), len(new.passed), new.total, switch, reason
    )


class ReleaseBook:
    """Remembers earlier models and the results of the model in use."""

    def __init__(self, file: Path | None = None) -> None:
        self._file = file or data_dir() / "releases.json"
        try:
            stored = json.loads(self._file.read_text("utf-8"))
            self._earlier = [str(name) for name in stored["earlier"]]
        except (OSError, ValueError, KeyError, TypeError):
            self._earlier = []

    @property
    def previous(self) -> str | None:
        return self._earlier[-1] if self._earlier else None

    async def compare(self, current: str, candidate: str, examine: Examiner) -> Decision:
        """Both models are tested now, under the same conditions."""
        if not candidate.strip() or candidate == current:
            raise MultiverseError("Choose a model that is not in use yet.")
        # The new one first: if it cannot be loaded, no time is lost.
        new = await examine(candidate)
        old = await examine(current)
        decision = decide(current, candidate, old, new)
        self._log(decision)
        return decision

    def switched(self, old: str) -> None:
        self._earlier.append(old)
        self._save()

    def rolled_back(self) -> None:
        self._earlier.pop()
        self._save()

    def _save(self) -> None:
        self._file.parent.mkdir(parents=True, exist_ok=True)
        part = self._file.with_suffix(".part")
        part.write_text(json.dumps({"earlier": self._earlier}, indent=2), "utf-8")
        part.replace(self._file)

    def _log(self, decision: Decision) -> None:
        self._file.parent.mkdir(parents=True, exist_ok=True)
        with self._file.with_name("comparisons.jsonl").open("a", encoding="utf-8") as file:
            file.write(json.dumps({"tasks": VERSION, **vars(decision)}) + "\n")
