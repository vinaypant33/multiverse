"""Save a picture of the visible part of the page."""

from __future__ import annotations

import asyncio
import base64
import io
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from PIL import Image

from multiverse.tools.base import Arguments, Tool
from multiverse.tools.context import Box, ToolContext
from multiverse.vision.geometry import black_out

class Screenshot(Arguments):
    pass


def _save(data: bytes, areas: list[Box], width: float, path: Path) -> tuple[int, int]:
    with Image.open(io.BytesIO(data)) as picture:
        image = picture.convert("RGB")
    black_out(image, areas, image.width / width)
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path)
    return image.size


async def run(context: ToolContext, arguments: Screenshot) -> dict[str, Any]:
    page = await context.page()
    # Look before and after, in case a private field moves in between.
    before = await context.private_areas(page)
    picture = await page.tab.send("Page.captureScreenshot", {"format": "png"})
    after = await context.private_areas(page)
    state = await page.call(await page.main_frame(), "page_state")
    name = f"{datetime.now():%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:8]}.png"
    path = context.screenshots / name
    width, height = await asyncio.to_thread(
        _save, base64.b64decode(picture["data"]), before + after, state["width"], path
    )
    return {"path": str(path), "width": width, "height": height}


TOOL = Tool(
    "screenshot", "Save a picture of the visible part of the page to a file.", Screenshot, run
)
