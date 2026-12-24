"""Turn collected examples into training data for a language model."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from multiverse.agent.prompt import add_plan, build_messages, offered_tools
from multiverse.learning.store import Example
from multiverse.tools import Toolbox

_CHECKED = 10  # every tenth goal is kept back to check the training


@dataclass(frozen=True)
class Export:
    train: int
    check: int
    folder: Path


def samples(example: Example) -> list[dict[str, Any]]:
    """One sample per good step: what the model saw, and the right tool call."""
    if not example.correct or example.status != "done":
        return []
    return [
        {
            "messages": [
                *add_plan(
                    build_messages(example.goal, step["history"], step["page"]),
                    step["note"] or "-", "",
                ),
                {
                    "role": "assistant", "content": "",
                    "tool_calls": [{
                        "type": "function",
                        "function": {
                            "name": step["tool"],
                            "arguments": json.dumps(step["arguments"], ensure_ascii=False),
                        },
                    }],
                },
            ]
        }
        for step in example.steps
        if step["success"] and step["page"]
    ]


def _is_kept_back(goal: str) -> bool:
    """The same goal always lands on the same side, so the check stays honest."""
    return hashlib.sha256(goal.casefold().encode()).digest()[0] % _CHECKED == 0


def export(examples: list[Example], folder: Path) -> Export:
    """Write train.jsonl and check.jsonl, without repeated samples."""
    folder.mkdir(parents=True, exist_ok=True)
    tools = offered_tools(Toolbox.schemas(), False)
    lines: dict[bool, dict[str, None]] = {True: {}, False: {}}
    for example in examples:
        for sample in samples(example):
            line = json.dumps({**sample, "tools": tools}, ensure_ascii=False)
            lines[_is_kept_back(example.goal)][line] = None
    for kept_back, name in ((False, "train.jsonl"), (True, "check.jsonl")):
        text = "".join(f"{line}\n" for line in lines[kept_back])
        (folder / name).write_text(text, "utf-8", newline="\n")
    return Export(len(lines[False]), len(lines[True]), folder)
