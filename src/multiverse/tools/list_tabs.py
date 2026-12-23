"""List the open tabs."""

from __future__ import annotations

from typing import Any

from multiverse.tools.base import Arguments, Tool
from multiverse.tools.context import ToolContext


class ListTabs(Arguments):
    pass


async def run(context: ToolContext, arguments: ListTabs) -> dict[str, Any]:
    tabs = await context.tabs()
    return {
        "tabs": [
            {
                "tab_id": number,
                "title": tab.title[:100],
                "url": tab.url,
                "current": tab.id == context.current_tab,
            }
            for number, tab in sorted(tabs.items())
        ]
    }


TOOL = Tool("list_tabs", "List the open browser tabs with their tab IDs.", ListTabs, run)
