"""Type into a text field."""

from __future__ import annotations

import asyncio
from typing import Any

from pydantic import Field

from multiverse.errors import ToolError
from multiverse.tools.base import Arguments, Tool
from multiverse.tools.context import ToolContext

_PROBLEMS = {
    "gone": ("stale_element", "The field is no longer on the page. Use read_page."),
    "not_editable": ("not_editable", "This element is not a text field."),
    "read_only": ("not_editable", "This field cannot be changed."),
    "no_focus": ("not_verified", "The field could not be activated."),
    "secret": ("needs_user", "Passwords, codes and card details must be typed by the user."),
}


class TypeText(Arguments):
    element_id: int = Field(ge=1, description="Element ID of the text field")
    text: str = Field(max_length=20000, description="Text to type")
    clear: bool = Field(default=True, description="Replace the current text. False adds to it")


def same_text(actual: str, expected: str) -> bool:
    """Compare while ignoring how browsers store line breaks and spaces."""

    def plain(text: str) -> str:
        lines = text.replace("\r\n", "\n").replace("\u00a0", " ").split("\n")
        return "\n".join(line.rstrip() for line in lines if line.strip())

    return plain(actual) == plain(expected)


async def run(context: ToolContext, arguments: TypeText) -> dict[str, Any]:
    ref = await context.element(arguments.element_id)
    details = await context.inspect(ref)
    if details["secret"]:
        raise ToolError(*_PROBLEMS["secret"])
    if not details["editable"]:
        raise ToolError(*_PROBLEMS["not_editable"])
    await context.locate(ref)
    ready = await context.call(ref, "prepare_text", arguments.text, arguments.clear)
    if ready["status"] in _PROBLEMS:
        raise ToolError(*_PROBLEMS[ready["status"]])
    if ready["status"] == "ready":
        if arguments.text:
            await ref.page.insert_text(arguments.text)
        elif arguments.clear and ready["had_text"]:
            await ref.page.key("Backspace", "Backspace", 8)
    actual = ""
    for _ in range(10):
        value = await context.call(ref, "read_value")
        if value is None:
            raise ToolError("not_verified", "The field disappeared after typing.")
        actual = value["value"]
        if same_text(actual, ready["expected"]):
            return {"field": ref.name, "value": actual[:200]}
        await asyncio.sleep(0.05)
    raise ToolError(
        "not_verified", f"The field now contains '{actual[:200]}' instead of the requested text."
    )


TOOL = Tool("type_text", "Type text into a field by its ID. Does not press Enter.", TypeText, run)
