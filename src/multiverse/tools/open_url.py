"""Open a web address in the current tab."""

from __future__ import annotations

import re
from typing import Any

from pydantic import Field

from multiverse.tools.base import Arguments, Tool
from multiverse.tools.context import ToolContext

_BARE_ADDRESS = re.compile(r"[a-z0-9-]+(\.[a-z0-9-]+)*\.[a-z]{2,}(:\d+)?([/?#].*)?", re.IGNORECASE)


class OpenUrl(Arguments):
    url: str = Field(description="Web address, for example https://example.com", max_length=4000)


async def run(context: ToolContext, arguments: OpenUrl) -> dict[str, Any]:
    url = arguments.url.strip()
    if _BARE_ADDRESS.fullmatch(url):
        url = f"https://{url}"
    page = await context.page()
    info = await page.tab.navigate(url)
    state = await page.call(await page.main_frame(), "page_state")
    result: dict[str, Any] = {"url": info.url, "title": info.title}
    if (state["status"] or 200) >= 400:
        result["http_status"] = state["status"]
    return result


TOOL = Tool("open_url", "Open a web address in the current tab.", OpenUrl, run)
