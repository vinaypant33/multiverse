import asyncio

import pytest
from PIL import Image

pytestmark = pytest.mark.browser


async def test_open_url(web):
    page = await web.visit("index")
    assert page == {"url": f"{web.site.url}/index", "title": "Test site"}
    assert (await web.visit("missing"))["http_status"] == 404
    await web.fails("open_url", "navigation_failed", url="javascript:alert(1)")
    await web.fails("open_url", "navigation_failed", url="http://127.0.0.1:1/")


async def test_read_page_form(web):
    await web.visit("form")
    page = await web.ok("read_page", whole_page=True)
    by_name = {element["name"]: element for element in page["elements"]}
    assert by_name["Full name"]["role"] == "textbox"
    assert by_name["Email"]["value"] == "old@example.com"
    assert by_name["Country"]["options"] == ["Choose", "India", "Nepal", "Closed"]
    assert by_name["Send me news"]["checked"] is False
    assert by_name["Unavailable"]["disabled"] is True
    assert by_name["Password"]["value"] == "(hidden)" and by_name["Password"]["private"]
    assert "secret-value" not in str(page)
    assert page["needs_user"] == "login"
    assert "Contact form" in page["page_text"]
    again = await web.ok("read_page", whole_page=True)
    assert [e["id"] for e in again["elements"]] == [e["id"] for e in page["elements"]]
    short = await web.ok("read_page", whole_page=True, max_elements=2)
    assert len(short["elements"]) == 2 and short["not_listed"] == len(page["elements"]) - 2


async def test_read_page_tricky(web):
    await web.visit("tricky")
    page = await web.ok("read_page", whole_page=True)
    names = [element["name"] for element in page["elements"]]
    for name in ("Shadow button", "Plain area", "Fancy box", "Chat box", ""):
        assert names.count(name) == 1, name
    assert "4321" not in str(page)


async def test_find_element(web):
    await web.visit("form")
    found = await web.ok("find_element", text="submit FORM")
    assert found["elements"][0]["name"] == "Submit form"
    await web.fails("find_element", "not_found", text="no such thing")


async def test_scroll_and_screen_only_reading(web):
    await web.visit("long")
    top = await web.ok("read_page")
    names = [element["name"] for element in top["elements"]]
    assert "First" in names and "Last" not in names and top["more_below"] >= 1
    down = await web.ok("scroll", direction="down")
    assert down["moved_pixels"] > 100 and not down["at_bottom"]
    assert (await web.ok("scroll", direction="up"))["at_top"]
    end = await web.ok("scroll", direction="bottom")
    assert end["at_bottom"]
    assert "Last" in [e["name"] for e in (await web.ok("read_page"))["elements"]]
    assert (await web.ok("scroll", direction="down"))["moved_pixels"] == 0
    inside = await web.find("Area start")
    moved = await web.ok("scroll", direction="bottom", element_id=inside)
    assert moved["moved_pixels"] > 500


async def test_wait_for(web):
    await web.visit("slow")
    await web.ok("wait_for", text="late BUTTON", timeout_seconds=5)
    await web.ok("wait_for", text="Loading data", gone=True, timeout_seconds=2)
    await web.ok("wait_for", url_contains="/slow")
    late = await web.fails("wait_for", "timeout", text="never", timeout_seconds=0.5)
    assert 0.4 < late.duration < 3
    await web.fails("wait_for", "invalid_arguments")


async def test_screenshot_hides_private_fields(web):
    await web.visit("form")
    shot = await web.ok("screenshot")
    connection = web.tools._context.session
    tab = await connection.first_tab()
    box = (
        await tab.send(
            "Runtime.evaluate",
            {
                "expression": "(({x,y,width,height})=>({x,y,width,height,w:innerWidth}))"
                "(document.querySelector('[type=password]').getBoundingClientRect())",
                "returnByValue": True,
            },
        )
    )["result"]["value"]
    with Image.open(shot["path"]) as image:
        assert image.size == (shot["width"], shot["height"])
        scale = image.width / box["w"]
        middle = image.crop(
            tuple(
                int(value * scale)
                for value in (box["x"], box["y"], box["x"] + box["width"], box["y"] + box["height"])
            )
        )
        assert middle.getextrema() == ((0, 0), (0, 0), (0, 0))
        assert image.getpixel((3, 3)) == (255, 255, 255)


async def test_tabs_and_go_back(web):
    await web.visit("index")
    await web.visit("popup")
    opened = await web.click("Open new tab")
    assert "new_tab" in opened["effects"]
    tabs = (await web.ok("list_tabs"))["tabs"]
    assert len(tabs) == 2 and [tab["current"] for tab in tabs].count(True) == 1
    switched = await web.ok("switch_tab", tab_id=opened["new_tab"])
    assert switched["url"].endswith("/index")
    await web.fails("switch_tab", "unknown_tab", tab_id=99)
    first = next(tab["tab_id"] for tab in tabs if tab["tab_id"] != opened["new_tab"])
    await web.ok("switch_tab", tab_id=first)
    assert (await web.ok("go_back"))["title"] == "Test site"
    await web.ok("wait_for", text="Local test pages")
    assert (await web.ok("go_back"))["url"] == "about:blank"
    await web.fails("go_back", "no_history")


async def test_closed_tab_is_reported(web):
    await web.visit("popup")
    opened = await web.click("Open new tab")
    await web.ok("switch_tab", tab_id=opened["new_tab"])
    session = web.tools._context.session
    await session.connection.send(
        "Target.closeTarget", {"targetId": web.tools._context.current_tab}
    )
    await asyncio.sleep(0.3)
    await web.fails("read_page", "tab_closed")
