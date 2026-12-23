"""The fallback rules, with a scripted model and without the real mouse."""

import base64
import io
import json

import pytest
from PIL import Image

from multiverse.tools import Toolbox
from multiverse.vision import VisionSettings
from multiverse.vision.client import Located
from multiverse.vision.fallback import View, VisionFallback

from .conftest import Driver, User

pytestmark = pytest.mark.browser


class Model:
    """Answers with prepared positions and remembers what it was asked."""

    def __init__(self):
        self.answers, self.asked, self.visible = [], [], True

    async def ensure_loaded(self):
        pass

    async def locate(self, image, target, wrong):
        self.asked.append((target, list(wrong)))
        answer = self.answers.pop(0) if self.answers else None
        return Located(*answer) if answer else None

    async def is_visible(self, image, statement):
        return self.visible

    async def close(self):
        pass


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


@pytest.fixture
async def eyes(web, tmp_path):
    from multiverse.safety import StopController

    model, user, stop = Model(), User(), StopController()
    vision = HiddenDesktop(VisionSettings(), stop, tmp_path / "log" / "f.jsonl", model)
    session = web.tools._context.session
    async with Toolbox(session, approver=user, stop=stop, vision=vision) as tools:
        driver = Driver(tools, web.site, user)
        driver.model, driver.vision = model, vision
        driver.log = lambda: [
            json.loads(line) for line in (tmp_path / "log" / "f.jsonl").read_text("utf-8").splitlines()
        ]
        yield driver


async def use(eyes, description, **more):
    return await eyes.tools.run("click_by_description", {"description": description, **more})


async def test_canvas_task(eyes):
    await eyes.visit("canvas")
    assert (await eyes.ok("read_page"))["elements"] == []
    eyes.model.answers = [(500, 500, "Start"), (700, 650, ""), (300, 700, "Finish")]
    for target in ("Start button", "red circle", "Finish button"):
        result = await use(eyes, target)
        assert result.success and result.method_used == "vision", result.error
    assert (await eyes.ok("list_tabs"))["tabs"][0]["title"] == "Canvas Task complete"
    assert eyes.user.questions == []
    assert [line["success"] for line in eyes.log()] == [True] * 3
    assert eyes.log()[0]["reason"].startswith("not_found")


async def test_three_attempts_then_the_user_is_asked(eyes):
    await eyes.visit("canvas")
    eyes.model.answers = [(100, 900, ""), None, (900, 900, ""), (500, 500, "")]
    result = await use(eyes, "Start button")
    assert (result.success, result.method_used, result.error.code) == (False, "vision", "needs_user")
    assert len(eyes.model.asked) == 3 and eyes.vision.clicks == 2
    assert eyes.model.asked[2][1] == [(100, 900)]
    assert eyes.log()[-1]["success"] is False and len(eyes.log()[-1]["attempts"]) == 3


async def test_risky_label_needs_approval_even_if_the_description_hides_it(eyes):
    await eyes.visit("canvas")
    eyes.model.answers = [(500, 500, "Start"), (700, 650, "")]
    await use(eyes, "Start button")
    await use(eyes, "red circle")
    eyes.model.answers = [(700, 700, "Delete all")]
    clicks = eyes.vision.clicks
    result = await use(eyes, "the red rectangle")
    assert result.error.code == "not_approved" and eyes.vision.clicks == clicks
    assert eyes.user.questions[-1].details == ("Text on the target: Delete all",)
    eyes.user.answer = True
    eyes.model.answers = [(700, 700, "Delete all")]
    assert (await use(eyes, "the red rectangle")).success


async def test_page_controls_are_checked_even_if_the_model_is_fooled(eyes):
    await eyes.visit("form")
    button = await eyes.find("Submit form")
    context = eyes.tools._context
    ref = await context.element(button)
    await eyes.ok("scroll", direction="bottom")
    box = await ref.page.call(ref.frame, "bounds", ref.local_id)
    view = await eyes.vision.look(context, ref.page)
    x = (box["x"] + box["width"] / 2) / view.image.width * 1000
    y = (box["y"] + box["height"] / 2) / view.image.height * 1000
    eyes.model.answers = [(x, y, "harmless")]
    result = await use(eyes, "a harmless picture")
    assert result.error.code == "not_approved" and eyes.site.submissions == []


async def test_captcha_is_left_to_the_user(eyes):
    await eyes.visit("canvas")
    result = await use(eyes, "I'm not a robot checkbox")
    assert result.error.code == "needs_user" and eyes.model.asked == []


async def test_unexpected_result_is_not_clicked_again(eyes):
    await eyes.visit("canvas")
    eyes.model.visible = False
    eyes.model.answers = [(500, 500, "Start")] * 3
    result = await use(eyes, "Start button", expected_result="A blue dog")
    assert result.error.code == "not_verified" and eyes.vision.clicks == 1


async def test_failed_click_falls_back_but_only_onto_the_same_element(eyes):
    await eyes.visit("popup")
    count = await eyes.find("Count")
    context = eyes.tools._context
    ref = await context.element(count)

    async def broken(x, y):
        pass

    ref.page.click_at = broken
    box = await ref.page.call(ref.frame, "bounds", ref.local_id)
    view = await eyes.vision.look(context, ref.page)
    x = (box["x"] + box["width"] / 2) / view.image.width * 1000
    y = (box["y"] + box["height"] / 2) / view.image.height * 1000
    eyes.model.answers = [(900, 900, ""), (x, y, "Count")]
    result = await eyes.tools.run("click", {"element_id": count})
    assert result.success and result.method_used == "vision", result.error
    assert eyes.vision.clicks == 1 and "Counted" in await eyes.text()
    line = eyes.log()[-1]
    assert line["reason"].startswith("not_verified")
    assert line["attempts"] == ["the model pointed at something else", "clicked and verified"]


async def test_without_vision_nothing_changes(web):
    await web.visit("canvas")
    await web.fails("click_by_description", "not_found", description="Start button")
    await web.visit("popup")
    result = await web.ok("click_by_description", description="Count")
    assert result["clicked"] == 'button "Count"'


async def test_what_is_under_the_pointer_in_nested_frames(web):
    await web.visit("iframe")
    await web.ok("wait_for", text="Inner deep")
    context = web.tools._context
    page = await context.page()
    for name in ("Outer button", "Inner same", "Middle button", "Inner deep"):
        ref = await context.element(await web.find(name))
        box = await page.call(ref.frame, "bounds", ref.local_id)
        point = await page.to_viewport(ref.frame, box["x"] + 5, box["y"] + 5)
        place = await context.element_at(page, point.x, point.y)
        assert place["control"]["name"] == name
    assert await context.element_at(page, 99999, 5) is None
