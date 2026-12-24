"""Vision fallback for tests: the browser's own picture and input, no real mouse."""

import base64
import io

from PIL import Image

from multiverse.vision.fallback import View, VisionFallback


class HiddenDesktop(VisionFallback):
    """Uses the browser's own picture and input instead of the desktop."""

    clicks = 0

    def start(self):
        pass

    async def look(self, context, page):
        data = await page.tab.send("Page.captureScreenshot", {"format": "png"})
        image = Image.open(io.BytesIO(base64.b64decode(data["data"]))).convert("RGB")
        return View(None, image, 1.0)

    async def _real_click(self, context, page, view, found, ref):
        self.clicks += 1
        x, y = found.x / 1000 * view.image.width, found.y / 1000 * view.image.height
        frame = ref.frame if ref else await page.main_frame()
        before = view.image
        outcome = await context.act(
            page, frame, ref.local_id if ref else 0, lambda: type(page).click_at(page, x, y)
        )
        changed = (await self.look(context, page)).image.tobytes() != before.tobytes()
        return {"changed": changed or bool(ref and outcome.received), **outcome.to_result()}
