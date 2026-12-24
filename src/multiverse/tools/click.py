"""Click an element."""

from __future__ import annotations

from typing import Any

from pydantic import Field

from multiverse.errors import ToolError
from multiverse.safety import ApprovalRequest
from multiverse.safety.gate import reason_to_ask_before_click
from multiverse.tools.base import Arguments, Tool
from multiverse.tools.context import ElementRef, ToolContext


class Click(Arguments):
    element_id: int = Field(ge=1, description="Element ID from read_page or find_element")


async def check(context: ToolContext, arguments: Click) -> ApprovalRequest | None:
    ref = await context.element(arguments.element_id)
    details = await context.inspect(ref)
    if details["type"] == "file":
        raise ToolError("needs_user", "Choosing a file must be done by the user.")
    if details.get("disabled"):
        raise ToolError("disabled", "The element is disabled.")
    reason = reason_to_ask_before_click(details)
    if reason is None:
        return None
    return await approval(context, "click", ref.label, reason, details)


async def approval(
    context: ToolContext, action: str, target: str, reason: str, details: dict[str, Any]
) -> ApprovalRequest:
    fields = details["form"]["fields"] if details["form"] else []
    url = (await (await context.page()).tab.info()).url
    return ApprovalRequest(
        action, target, reason, url, tuple(f"{item['name']}: {item['value']}" for item in fields)
    )


async def run(context: ToolContext, arguments: Click) -> dict[str, Any]:
    ref = await context.element(arguments.element_id)
    before = await context.inspect(ref)
    x, y = await context.locate(ref)
    outcome = await context.act(
        ref.page, ref.frame, ref.local_id, lambda: ref.page.click_at(x, y)
    )
    if not outcome.received:
        raise ToolError("not_verified", "The click did not reach the element.")
    result = {"clicked": ref.label, **outcome.to_result()}
    if before["type"] in ("checkbox", "radio") and "navigated" not in outcome.effects:
        after = await context.call(ref, "inspect_element")
        if after is not None:
            wanted = True if before["type"] == "radio" else not before["checked"]
            if after["checked"] is not wanted:
                raise ToolError("not_changed", f"The {before['type']} did not change.")
            result["checked"] = after["checked"]
    if before["submits"] and "navigated" not in outcome.effects:
        problems = await form_problems(context, ref)
        if problems:
            listed = "; ".join(f"{item['name']}: {item['problem']}" for item in problems)
            raise ToolError("form_incomplete", f"The form was not sent. {listed}")
    return result


async def form_problems(context: ToolContext, ref: ElementRef) -> list[dict[str, str]]:
    try:
        return await context.call(ref, "form_problems")
    except ToolError:
        return []  # the page was replaced, so the form did its job


async def look_and_click(
    context: ToolContext, arguments: Click, reason: ToolError, approved: bool
) -> dict[str, Any]:
    ref = await context.element(arguments.element_id)
    await context.inspect(ref)
    return await context.vision.click(
        context, ref.label, reason, tool="click", ref=ref, approved=approved
    )


TOOL = Tool(
    "click",
    "Click a button, link or other element by its ID.",
    Click,
    run,
    check,
    look_and_click,
    # Only cases in which the first click certainly did not arrive.
    frozenset({"not_verified", "not_ready"}),
)
