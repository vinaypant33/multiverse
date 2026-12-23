"""Return to the previous page."""

from __future__ import annotations

import asyncio
from typing import Any

from multiverse.errors import CdpError, FrameGoneError, ToolError
from multiverse.tools.base import Arguments, Tool
from multiverse.tools.context import ToolContext


class GoBack(Arguments):
    pass


async def run(context: ToolContext, arguments: GoBack) -> dict[str, Any]:
    page = await context.page()
    history = await page.tab.send("Page.getNavigationHistory")
    target = history["currentIndex"] - 1
    if target < 0:
        raise ToolError("no_history", "There is no previous page.")
    entry = history["entries"][target]
    await page.tab.send("Page.navigateToHistoryEntry", {"entryId": entry["id"]})
    try:
        async with asyncio.timeout(15):
            while True:
                try:
                    history = await page.tab.send("Page.getNavigationHistory")
                    if history["currentIndex"] == target and not page.loading:
                        if (await page.call(await page.main_frame(), "page_state"))["ready"]:
                            break
                except (CdpError, FrameGoneError):
                    pass  # the old page is still being replaced
                await asyncio.sleep(0.05)
    except TimeoutError:
        raise ToolError("not_verified", "The previous page did not open.") from None
    info = await page.tab.info()
    return {"url": info.url, "title": info.title}


TOOL = Tool("go_back", "Go back to the previous page in this tab.", GoBack, run)
