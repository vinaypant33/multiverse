"""List what can be used on the page."""

from __future__ import annotations

from typing import Any

from pydantic import Field

from multiverse.tools.base import Arguments, Tool
from multiverse.tools.context import ToolContext


class ReadPage(Arguments):
    whole_page: bool = Field(
        default=False, description="Also list elements that need scrolling to be seen"
    )
    max_elements: int = Field(default=60, ge=1, le=300, description="Longest list to return")


async def run(context: ToolContext, arguments: ReadPage) -> dict[str, Any]:
    view = await context.read(arguments.whole_page, text_limit=1500)
    elements = view["elements"]
    result = {
        "url": view["url"],
        "title": view["title"],
        "elements": elements[: arguments.max_elements],
        "page_text": view["text"],
        "more_above": view["above"],
        "more_below": view["below"],
    }
    if len(elements) > arguments.max_elements:
        result["not_listed"] = len(elements) - arguments.max_elements
    if view["needs_user"]:
        result["needs_user"] = view["needs_user"]
    return result


TOOL = Tool(
    "read_page",
    "List the buttons, links and fields on the page with their element IDs, and the visible text.",
    ReadPage,
    run,
)
