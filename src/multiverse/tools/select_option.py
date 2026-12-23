"""Choose an option in a dropdown."""

from __future__ import annotations

import asyncio
from typing import Any

from pydantic import Field

from multiverse.errors import ToolError
from multiverse.tools.base import Arguments, Tool
from multiverse.tools.context import ToolContext

_PROBLEMS = {
    "gone": ("stale_element", "The dropdown is no longer on the page. Use read_page."),
    "not_dropdown": (
        "not_dropdown", "This is not a standard dropdown. Click it, then click the option."
    ),
    "disabled": ("disabled", "The dropdown is disabled."),
    "option_disabled": ("disabled", "This option is disabled."),
}


class SelectOption(Arguments):
    element_id: int = Field(ge=1, description="Element ID of the dropdown")
    option: str = Field(max_length=500, description="Option to choose, as shown in the list")


async def run(context: ToolContext, arguments: SelectOption) -> dict[str, Any]:
    ref = await context.element(arguments.element_id)
    await context.inspect(ref)
    chosen = await context.call(ref, "select_option", arguments.option)
    if chosen["status"] in _PROBLEMS:
        raise ToolError(*_PROBLEMS[chosen["status"]])
    if chosen["status"] == "no_option":
        raise ToolError("no_option", f"Available options: {', '.join(chosen['options'])}")
    await asyncio.sleep(0.1)  # some pages undo a choice in their own code
    result = {"dropdown": ref.name, "selected": chosen["selected"]}
    if ref.page.loading:
        await ref.page.settle()
        return {**result, "effects": ["navigated"]}
    value = await context.call(ref, "read_value")
    if value is not None and chosen["selected"] not in value["value"]:
        raise ToolError("not_verified", f"The dropdown shows '{value['value']}' instead.")
    return result


TOOL = Tool("select_option", "Choose an option in a dropdown by its ID.", SelectOption, run)
