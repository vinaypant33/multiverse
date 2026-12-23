import asyncio

import pytest

pytestmark = pytest.mark.browser


async def test_fill_and_submit_form_only_with_approval(web):
    await web.visit("form")
    values = {
        "Full name": 'आशा "Rao" </script> ${1+1}',
        "Email": "new@example.com",
        "Visit date": "2027-01-15",
        "Message": "line one\nline two",
    }
    for name, value in values.items():
        await web.ok("type_text", element_id=await web.find(name), text=value)
    await web.ok("type_text", element_id=await web.find("Message"), text="!", clear=False)
    await web.ok("select_option", element_id=await web.find("Country"), option="nepal")
    assert (await web.click("Send me news"))["checked"] is True
    assert (await web.click("Large"))["checked"] is True

    submit = await web.find("Submit form")
    await web.fails("click", "not_approved", element_id=submit)
    assert web.site.submissions == []
    question = web.user.questions[-1]
    assert "Email: new@example.com" in question.details
    assert "Country: Nepal" in question.details and "Large: selected" in question.details
    assert "Small: selected" not in question.details
    assert "secret-value" not in str(question)

    web.user.answer = True
    assert "navigated" in (await web.ok("click", element_id=submit))["effects"]
    sent = web.site.submissions
    assert len(sent) == 1
    assert sent[0]["name"] == values["Full name"]
    assert sent[0]["message"].replace("\r", "") == "line one\nline two!"
    assert (sent[0]["country"], sent[0]["news"], sent[0]["size"]) == ("np", "on", "l")
    assert sent[0]["date"] == "2027-01-15"


async def test_type_text_limits(web):
    await web.visit("form")
    for private in ("Password", "Card number"):
        await web.fails(
            "type_text", "needs_user", element_id=await web.find(private), text="hunter2"
        )
    await web.fails(
        "type_text", "not_verified", element_id=await web.find("Short code"), text="12345"
    )
    await web.fails(
        "type_text", "not_editable", element_id=await web.find("Reference"), text="x"
    )
    await web.fails("type_text", "not_editable", element_id=await web.find("Country"), text="x")
    name = await web.find("Full name")
    await web.ok("type_text", element_id=name, text="abc")
    assert (await web.ok("type_text", element_id=name, text=""))["value"] == ""
    await web.fails("click", "needs_user", element_id=await web.find("Attachment"))
    await web.fails("click", "disabled", element_id=await web.find("Unavailable"))


async def test_enter_key(web):
    await web.visit("form")
    await web.ok("type_text", element_id=await web.find("Full name"), text="A")
    await web.fails("press_key", "not_approved", key="Enter")
    assert web.site.submissions == []
    asked = len(web.user.questions)
    await web.ok("type_text", element_id=await web.find("Search the site"), text="shoes")
    result = await web.ok("press_key", key="Enter")
    assert result["url"].endswith("/index?q=shoes")
    assert len(web.user.questions) == asked


async def test_keys(web):
    await web.visit("form")
    await web.ok("type_text", element_id=await web.find("Full name"), text="hello")
    await web.ok("press_key", key="Backspace")
    assert (await web.ok("find_element", text="Full name"))["elements"][0]["value"] == "hell"
    await web.ok("press_key", key="Control+A")
    await web.ok("press_key", key="Delete")
    assert "value" not in (await web.ok("find_element", text="Full name"))["elements"][0]
    await web.ok("press_key", key="Tab")
    await web.ok("press_key", key="Tab")
    await web.fails("press_key", "needs_user", key="Backspace")
    await web.fails("press_key", "invalid_arguments", key="F5")


async def test_dropdowns(web):
    await web.visit("dropdown")
    colour = await web.find("Colour")
    await web.ok("select_option", element_id=colour, option="नीला")
    assert "Colour is नीला" in await web.text()
    missing = await web.fails("select_option", "no_option", element_id=colour, option="Pink")
    assert "Green" in missing.error.message
    await web.fails(
        "select_option", "not_verified", element_id=await web.find("Stubborn"), option="Second"
    )
    opener = await web.find("Choose a city")
    await web.fails("select_option", "not_dropdown", element_id=opener, option="Delhi")
    await web.ok("click", element_id=opener)
    await web.click("Mumbai")
    assert "City is Mumbai" in await web.text()


async def test_popups(web):
    await web.visit("popup")
    alert = await web.click("Show alert")
    assert alert["dialogs"] == [{"type": "alert", "message": "Hello from the page"}]
    await web.click("Basket")
    assert web.user.questions[-1].details == ("Empty the basket?",)
    assert "Kept" in await web.text()
    web.user.answer = True
    await web.click("Basket")
    assert "Emptied" in await web.text()
    web.user.answer = False
    count = await web.find("Count")
    await web.click("Show panel")
    await web.fails("click", "covered", element_id=count)
    await web.fails("click", "not_approved", element_id=await web.find("Yes"))
    await web.click("Close panel")
    await web.ok("click", element_id=count)
    assert "Counted" in await web.text()


async def test_frames(web):
    await web.visit("iframe")
    await web.ok("wait_for", text="Middle button")
    await web.ok("wait_for", text="Inner deep")
    page = await web.ok("read_page")
    names = [element["name"] for element in page["elements"]]
    assert "Inner far" not in names
    for name in ("Outer button", "Inner same", "Middle button", "Inner deep"):
        assert name in names
    for name in ("same", "deep", "far"):
        await web.click(f"Inner {name}")
        await web.ok("wait_for", text=f"Clicked {name}", timeout_seconds=2)
        await web.ok("type_text", element_id=await web.find(f"Field {name}"), text=f"T{name}")
        await web.ok("wait_for", text=f"Typed T{name}", timeout_seconds=2)
        await web.ok("press_key", key="Escape")
        await web.ok("wait_for", text=f"Escaped {name}", timeout_seconds=2)
    await web.click("Middle button")
    await web.ok("wait_for", text="Middle works", timeout_seconds=2)


async def test_slow_content(web):
    await web.visit("slow")
    await web.ok("wait_for", text="Late button")
    await web.click("Late button")
    assert "navigated" not in (await web.ok("wait_for", text="Late done"))
    result = await web.click("Slow link")
    assert result["url"].endswith("/index?delay=1.2")
    assert (await web.ok("find_element", text="Form"))["matches"] >= 1


async def test_click_scrolls_into_view(web):
    await web.visit("long")
    await web.click("Last")
    await web.click("Area end")
    text = await web.text()
    names = [e["name"] for e in (await web.ok("read_page", whole_page=True))["elements"]]
    assert "Last done" in names and "Area done" in names, text


async def test_tricky_elements(web):
    await web.visit("tricky")
    await web.click("Moving")
    await web.click("Shadow button")
    assert "Shadow works" in await web.text()
    assert (await web.click("Fancy box"))["checked"] is True
    await web.click("Silent")
    await web.ok("type_text", element_id=await web.find("Chat box"), text="Namaste")
    await web.fails("press_key", "not_approved", key="Enter")
    for risky in ("Delete everything", "संदेश भेजें"):
        await web.fails("click", "not_approved", element_id=await web.find(risky))
    page = await web.ok("read_page", whole_page=True)
    unnamed = next(e["id"] for e in page["elements"] if e["role"] == "button" and not e["name"])
    await web.fails("click", "not_approved", element_id=unnamed)
    for sign in ("Deleted", "Message sent", "Icon"):
        assert sign not in page["page_text"]
    await web.fails("type_text", "needs_user", element_id=await web.find("PIN"), text="1")


async def test_changed_and_removed_elements_are_refused(web):
    await web.visit("tricky")
    swap = await web.find("Safe action")
    tab = await web.tools._context.session.first_tab()
    await tab.send("Runtime.evaluate", {"expression": "swap.textContent='Buy now'"})
    await web.fails("click", "stale_element", element_id=swap)
    again = await web.find("Buy now")

    async def approve_but_page_changes(request):
        await tab.send("Runtime.evaluate", {"expression": "swap.textContent='Pay 9999'"})
        return True

    web.tools._context.gate._approver = approve_but_page_changes
    await web.fails("click", "stale_element", element_id=again)
    assert "Swapped clicked" not in await web.text()
    await tab.send("Runtime.evaluate", {"expression": "swap.remove()"})
    await web.fails("click", "stale_element", element_id=again)
    await web.visit("index")
    await web.fails("click", "stale_element", element_id=again)
    await web.fails("click", "unknown_element", element_id=9999)


async def test_stop_interrupts_a_running_tool(web):
    await web.visit("index")
    waiting = asyncio.create_task(web.tools.run("wait_for", {"text": "never"}))
    await asyncio.sleep(0.3)
    web.tools.stop.stop()
    result = await asyncio.wait_for(waiting, 1)
    assert result.error.code == "stopped"
    await web.fails("read_page", "stopped")
    web.tools.stop.resume()
    await web.ok("read_page")


async def test_without_an_approver_risky_actions_are_refused(web):
    web.tools._context.gate._approver = None
    await web.visit("form")
    await web.fails("click", "needs_approval", element_id=await web.find("Submit form"))
    assert web.site.submissions == []


async def test_crashed_browser_is_reported(web):
    await web.visit("index")
    await web.tools._context.session.close()
    await web.fails("read_page", "disconnected")
