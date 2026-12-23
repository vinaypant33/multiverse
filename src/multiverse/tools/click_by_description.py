"""Click something that has no element ID, such as a drawing on a canvas."""

from __future__ import annotations

from typing import Any

from pydantic import Field

from multiverse.errors import ToolError
from multiverse.safety import ApprovalRequest
from multiverse.tools import click
from multiverse.tools.base import Arguments, Tool
from multiverse.tools.context import ToolContext
from multiverse.tools.find_element import score


class ClickByDescription(Arguments):
    description: str = Field(
        min_length=2, max_length=200, description="What to click, for example: red circle"
    )
    expected_result: str = Field(
        default="", max_length=200, description="What should be visible afterwards, if known"
    )


async def _same_name(context: ToolContext, description: str) -> click.Click | None:
    """The only element with exactly this name, if there is one."""
    view = await context.read(whole_page=True, text_limit=0)
    matches = [item["id"] for item in view["elements"] if score(item["name"], description) == 4]
    return click.Click(element_id=matches[0]) if len(matches) == 1 else None


async def check(context: ToolContext, arguments: ClickByDescription) -> ApprovalRequest | None:
    known = await _same_name(context, arguments.description)
    return await click.check(context, known) if known else None


async def run(context: ToolContext, arguments: ClickByDescription) -> dict[str, Any]:
    known = await _same_name(context, arguments.description)
    if known is None:
        raise ToolError("not_found", "The page has no element with this name.")
    return await click.run(context, known)


async def look_and_click(
    context: ToolContext, arguments: ClickByDescription, reason: ToolError, approved: bool
) -> dict[str, Any]:
    known = await _same_name(context, arguments.description)
    return await context.vision.click(
        context,
        arguments.description,
        reason,
        tool="click_by_description",
        ref=await context.element(known.element_id) if known else None,
        approved=approved,
        expected=arguments.expected_result,
    )


TOOL = Tool(
    "click_by_description",
    "Click something by describing it. Use only if read_page does not list it.",
    ClickByDescription,
    run,
    check,
    look_and_click,
    frozenset({"not_found", *click.TOOL.fallback_codes}),
)
