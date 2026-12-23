"""Press a key."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

from multiverse.errors import ToolError
from multiverse.safety import ApprovalRequest
from multiverse.safety.gate import reason_to_ask_before_key
from multiverse.tools.base import Arguments, Tool
from multiverse.tools.click import approval
from multiverse.tools.context import ToolContext

_SHIFT, _CONTROL = 8, 2
_KEYS: dict[str, dict[str, Any]] = {
    "Enter": {"key": "Enter", "code": "Enter", "number": 13, "text": "\r"},
    "Tab": {"key": "Tab", "code": "Tab", "number": 9},
    "Shift+Tab": {"key": "Tab", "code": "Tab", "number": 9, "modifiers": _SHIFT},
    "Escape": {"key": "Escape", "code": "Escape", "number": 27},
    "Space": {"key": " ", "code": "Space", "number": 32, "text": " "},
    "Backspace": {"key": "Backspace", "code": "Backspace", "number": 8},
    "Delete": {"key": "Delete", "code": "Delete", "number": 46},
    "ArrowUp": {"key": "ArrowUp", "code": "ArrowUp", "number": 38},
    "ArrowDown": {"key": "ArrowDown", "code": "ArrowDown", "number": 40},
    "ArrowLeft": {"key": "ArrowLeft", "code": "ArrowLeft", "number": 37},
    "ArrowRight": {"key": "ArrowRight", "code": "ArrowRight", "number": 39},
    "Home": {"key": "Home", "code": "Home", "number": 36},
    "End": {"key": "End", "code": "End", "number": 35},
    "PageUp": {"key": "PageUp", "code": "PageUp", "number": 33},
    "PageDown": {"key": "PageDown", "code": "PageDown", "number": 34},
    "Control+A": {
        "key": "a", "code": "KeyA", "number": 65, "modifiers": _CONTROL, "commands": ("selectAll",),
    },
}


class PressKey(Arguments):
    key: Literal[
        "Enter", "Tab", "Shift+Tab", "Escape", "Space", "Backspace", "Delete", "ArrowUp",
        "ArrowDown", "ArrowLeft", "ArrowRight", "Home", "End", "PageUp", "PageDown", "Control+A",
    ] = Field(description="Key to press")


async def check(context: ToolContext, arguments: PressKey) -> ApprovalRequest | None:
    focus = await context.focused()
    element = focus[1] if focus and focus[1]["id"] else None
    if element and element["secret"]:
        raise ToolError("needs_user", "The user must complete private fields.")
    reason = reason_to_ask_before_key(arguments.key, element)
    if reason is None:
        return None
    if element is None:
        element = {"name": "", "role": "page", "form": None}
    target = f'{element["role"]} "{element["name"]}"'
    return await approval(context, f"press {arguments.key} in", target, reason, element)


async def run(context: ToolContext, arguments: PressKey) -> dict[str, Any]:
    page = await context.page()
    focus = await context.focused()
    frame = focus[0] if focus else await page.main_frame()
    key = dict(_KEYS[arguments.key])
    outcome = await context.act(page, frame, 0, lambda: page.key(**key))
    if not outcome.received:
        raise ToolError("not_verified", "The page did not receive the key.")
    return {"pressed": arguments.key, **outcome.to_result()}


TOOL = Tool(
    "press_key", "Press one key, for example Enter, Tab or Escape.", PressKey, run, check
)
