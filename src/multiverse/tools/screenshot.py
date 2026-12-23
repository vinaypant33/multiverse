"""Save a picture of the visible part of the page."""

from __future__ import annotations

import asyncio
import base64
import io
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

from multiverse.browser.page import Page
from multiverse.errors import FrameGoneError
from multiverse.tools.base import Arguments, Tool
from multiverse.tools.context import ToolContext

Area = tuple[float, float, float, float]


class Screenshot(Arguments):
    pass


async def _private_areas(page: Page) -> list[Area]:
    areas = []
    for frame in await page.frames():
        try:
            for box in await page.call(frame, "private_areas"):
                start = await page.to_viewport(frame, box["x"], box["y"])
                areas.append((start.x, start.y, start.x + box["width"], start.y + box["height"]))
        except FrameGoneError:
            if frame.parent is None:
                raise
    return areas


def _save(data: bytes, areas: list[Area], width: float, path: Path) -> tuple[int, int]:
    with Image.open(io.BytesIO(data)) as picture:
        image = picture.convert("RGB")
    scale = image.width / width
    draw = ImageDraw.Draw(image)
    for left, top, right, bottom in areas:
        draw.rectangle(
            (left * scale - 2, top * scale - 2, right * scale + 2, bottom * scale + 2), fill="black"
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path)
    return image.size


async def run(context: ToolContext, arguments: Screenshot) -> dict[str, Any]:
    page = await context.page()
    # Look before and after, in case a private field moves in between.
    before = await _private_areas(page)
    picture = await page.tab.send("Page.captureScreenshot", {"format": "png"})
    after = await _private_areas(page)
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
