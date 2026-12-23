"""Wait for something to happen on the page."""

from __future__ import annotations

import asyncio
from typing import Any

from pydantic import Field, model_validator

from multiverse.errors import FrameGoneError, ToolError
from multiverse.tools.base import Arguments, Tool
from multiverse.tools.context import ToolContext


class WaitFor(Arguments):
    text: str = Field(default="", max_length=500, description="Text to wait for on the page")
    url_contains: str = Field(default="", max_length=500, description="Part of the web address")
    gone: bool = Field(default=False, description="Wait until the text disappears instead")
    timeout_seconds: float = Field(default=10, gt=0, le=60, description="Longest time to wait")

    @model_validator(mode="after")
    def _needs_a_condition(self) -> WaitFor:
        if not self.text.strip() and not self.url_contains:
            raise ValueError("Give text or url_contains.")
        return self


async def _has_text(context: ToolContext, text: str) -> bool:
    page = await context.page()
    for frame in await page.frames():
        try:
            if frame.parent and not (await page.to_viewport(frame, 0, 0)).visible:
                continue
            if await page.call(frame, "has_text", text):
                return True
        except FrameGoneError:
            if frame.parent is None:
                raise
    return False


async def run(context: ToolContext, arguments: WaitFor) -> dict[str, Any]:
    page = await context.page()
    try:
        async with asyncio.timeout(arguments.timeout_seconds):
            while True:
                try:
                    url = (await page.tab.info()).url
                    if arguments.url_contains in url and (
                        not arguments.text.strip()
                        or await _has_text(context, arguments.text.strip()) is not arguments.gone
                    ):
                        return {"found": True, "url": url}
                except FrameGoneError:
                    pass  # the page is changing, so look again
                await asyncio.sleep(0.15)
    except TimeoutError:
        raise ToolError(
            "timeout", f"This did not happen within {arguments.timeout_seconds:g} seconds."
        ) from None


TOOL = Tool("wait_for", "Wait until text appears or the address changes.", WaitFor, run)
