import asyncio
import threading

import pytest

from multiverse.errors import StoppedError, ToolError
from multiverse.safety import ApprovalRequest, SafetyGate, StopController
from multiverse.safety.gate import reason_to_ask_before_click, reason_to_ask_before_key

REQUEST = ApprovalRequest("click", "button", "why", "http://x")


def element(name="", role="button", **changes):
    return {
        "name": name, "role": role, "editable": False, "submits": False, "navigates": False,
        "search": False, "in_dialog": False, "form": None, **changes,
    }


@pytest.mark.parametrize(
    "item",
    [
        element("Send"), element("Place order"), element("DELETE item"), element("Pay ₹500"),
        element("भेजें"), element("ख़रीदें"), element("अभी खरीदें"), element("हटाएं"),
        element("Bhejo"), element("Abhi kharido"), element("hata do"), element(""),
        element("Sign up"), element("Delete", "link", navigates=True),
        element("OK", in_dialog=True), element("हाँ", in_dialog=True),
        element("Go", submits=True, form={"search": False}),
    ],
)
def test_risky_clicks_ask(item):
    assert reason_to_ask_before_click(item)


@pytest.mark.parametrize(
    "item",
    [
        element("Next"), element("Show more"), element("Add to cart"), element("Sender details"),
        element("How to send a parcel", "link", navigates=True), element("OK"),
        element("I agree to terms", "checkbox"), element("आगे"),
        element("Go", submits=True, form={"search": True}),
    ],
)
def test_harmless_clicks_do_not_ask(item):
    assert reason_to_ask_before_click(item) is None


def test_key_rules():
    field = element("Name", "textbox", editable=True)
    assert reason_to_ask_before_key("Enter", field)
    assert reason_to_ask_before_key("Enter", {**field, "search": True}) is None
    assert reason_to_ask_before_key("Enter", {**field, "search": True, "form": {"search": False}})
    assert reason_to_ask_before_key("Space", field) is None
    assert reason_to_ask_before_key("Space", element("Delete"))
    assert reason_to_ask_before_key("Delete", None)
    assert reason_to_ask_before_key("Delete", field) is None
    assert reason_to_ask_before_key("Tab", None) is None


@pytest.mark.parametrize("answer", [False, None, "yes", 1])
async def test_only_a_clear_yes_counts(answer):
    async def approver(_):
        return answer

    with pytest.raises(ToolError):
        await SafetyGate(approver).require(REQUEST)


async def test_no_answer_counts_as_no(monkeypatch):
    monkeypatch.setattr("multiverse.safety.gate.APPROVAL_SECONDS", 0.05)
    assert await SafetyGate(lambda _: asyncio.sleep(10, True)).ask(REQUEST) is False


async def test_stop_works_from_another_thread():
    stop = StopController()
    threading.Timer(0.1, stop.stop).start()
    with pytest.raises(StoppedError):
        await asyncio.wait_for(stop.run(asyncio.sleep(10)), 2)
    with pytest.raises(StoppedError):
        await stop.run(asyncio.sleep(0))
    stop.resume()
    assert await stop.run(asyncio.sleep(0, "done")) == "done"
