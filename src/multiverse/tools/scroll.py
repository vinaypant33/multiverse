"""Scroll the page or an area inside it."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

from multiverse.errors import ToolError
from multiverse.tools.base import Arguments, Tool
from multiverse.tools.context import ToolContext


class Scroll(Arguments):
    direction: Literal["up", "down", "top", "bottom"] = Field(description="Where to scroll")
    screens: float = Field(default=1, gt=0, le=20, description="How many screens to move")
    element_id: int = Field(
        default=0, ge=0, description="Scroll the area around this element. 0 means the page"
    )


async def run(context: ToolContext, arguments: Scroll) -> dict[str, Any]:
    page = await context.page()
    if arguments.element_id:
        ref = await context.element(arguments.element_id)
        moved = await context.call(ref, "scroll", arguments.direction, arguments.screens)
    else:
        frame = await page.main_frame()
        moved = await page.call(frame, "scroll", 0, arguments.direction, arguments.screens)
    if moved["status"] == "gone":
        raise ToolError("stale_element", "The element is no longer on the page. Use read_page.")
    at_end = moved["at_top"] if arguments.direction in ("up", "top") else moved["at_bottom"]
    if not moved["moved"] and not at_end:
        raise ToolError("not_verified", "The page did not scroll.")
    return {
        "moved_pixels": moved["moved"],
        "at_top": moved["at_top"],
        "at_bottom": moved["at_bottom"],
    }


TOOL = Tool("scroll", "Scroll up or down, or to the top or bottom.", Scroll, run)
