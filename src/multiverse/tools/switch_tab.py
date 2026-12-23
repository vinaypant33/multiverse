"""Use another tab."""

from __future__ import annotations

from typing import Any

from pydantic import Field

from multiverse.errors import ToolError
from multiverse.tools.base import Arguments, Tool
from multiverse.tools.context import ToolContext


class SwitchTab(Arguments):
    tab_id: int = Field(ge=1, description="Tab ID from list_tabs")


async def run(context: ToolContext, arguments: SwitchTab) -> dict[str, Any]:
    tab = (await context.tabs()).get(arguments.tab_id)
    if tab is None:
        raise ToolError("unknown_tab", f"There is no tab {arguments.tab_id}. Use list_tabs.")
    await context.switch(tab)
    page = await context.page()
    state = await page.call(await page.main_frame(), "page_visible")
    if not state:
        raise ToolError("not_verified", "The tab did not come to the front.")
    info = await page.tab.info()
    return {"tab_id": arguments.tab_id, "title": info.title[:100], "url": info.url}


TOOL = Tool("switch_tab", "Switch to another browser tab by its tab ID.", SwitchTab, run)
