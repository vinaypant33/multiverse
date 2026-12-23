"""Find an element by its name, anywhere on the page."""

from __future__ import annotations

from typing import Any

from pydantic import Field

from multiverse.errors import ToolError
from multiverse.tools.base import Arguments, Tool
from multiverse.tools.context import ToolContext


class FindElement(Arguments):
    text: str = Field(
        min_length=1, max_length=200, description="Name of the button, link or field"
    )


def score(name: str, wanted: str) -> int:
    """How well a name fits, from 0 (not at all) to 4 (exactly)."""
    name, wanted = (" ".join(value.casefold().split()) for value in (name, wanted))
    if name == wanted:
        return 4
    if name.startswith(wanted):
        return 3
    if wanted in name:
        return 2
    return 1 if wanted and all(word in name for word in wanted.split()) else 0


async def run(context: ToolContext, arguments: FindElement) -> dict[str, Any]:
    view = await context.read(whole_page=True, text_limit=0)
    scored = [(score(element["name"], arguments.text), element) for element in view["elements"]]
    matches = [pair for pair in scored if pair[0]]
    if not matches:
        raise ToolError("not_found", "No element has this name.")
    matches.sort(key=lambda pair: -pair[0])
    return {"elements": [element for _, element in matches[:5]], "matches": len(matches)}


TOOL = Tool(
    "find_element", "Find a button, link or field by its name and get its ID.", FindElement, run
)
