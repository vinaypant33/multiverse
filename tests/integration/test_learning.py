"""Collecting, exporting and releasing. The user is played with real browser input."""

import asyncio
import json
import sqlite3

import httpx
import pytest

from multiverse.evaluation import Report, run_tasks
from multiverse.evaluation.heldout import HELD_OUT
from multiverse.errors import MultiverseError
from multiverse.history import HistoryStore
from multiverse.learning import Example, LearningStore
from multiverse.learning.dataset import export, samples
from multiverse.learning.release import ReleaseBook, decide
from multiverse.preferences import Preferences
from multiverse.profiles import ProfileManager
from multiverse.service import BusyError, Service
from multiverse.tools import Toolbox

from .test_agent_rules import DONE, Script

CLICK = ("click", {"element": "Add Red Mug to cart"})


@pytest.fixture
async def work(site, tmp_path):
    script, history = Script(), HistoryStore(tmp_path / "h.sqlite3")
    learning = LearningStore(tmp_path / "l.sqlite3")
    async with ProfileManager(tmp_path) as manager:
        manager.create("agent")
        service = Service(
            manager, history, Preferences(learn=True), headless=True, learning=learning,
            transport=httpx.MockTransport(script),
        )
        service.script, service.site, service.file = script, site, tmp_path / "l.sqlite3"
        yield service
        await service.close()
    learning.close()
    history.close()


@pytest.mark.browser
async def test_only_judged_tasks_are_kept(work):
    finished = []
    work.watch(lambda kind, data: finished.append(data) if kind == "finished" else None)
    for correct, kept in ((None, 0), (True, 1), (False, 2)):
        work.script.calls = [CLICK, DONE]
        number = work.start("Buy a mug, call 98765 43210", "agent", url=f"{work.site.url}/shop")
        await work.wait()
        assert finished[-1]["judge"] and len(work.learning.list()) == max(0, kept - 1)
        work.judge(number, correct)
        assert not work.judge(number, True)  # only one answer counts
        assert len(work.learning.list()) == kept
    good = work.learning.list()[1]
    assert good.correct and good.goal == "Buy a mug, call [phone]"
    first, last = samples(good)
    assert first["messages"][-1]["tool_calls"][0]["function"]["name"] == "click"
    assert "Add Red Mug to cart" in first["messages"][1]["content"]
    assert 'click button "Add Red Mug to cart" -> ok' in last["messages"][1]["content"]
    assert samples(work.learning.list()[0]) == []  # a wrong task is no example to follow

    work.preferences = Preferences()
    work.script.calls = [DONE]
    work.start("x", "agent")
    await work.wait()
    assert not finished[-1]["judge"]


@pytest.mark.browser
async def test_a_demonstration_is_recorded_like_the_steps_of_the_agent(work):
    await work.start_recording("Send a message", "agent", f"{work.site.url}/contact")
    with pytest.raises(BusyError):
        work.start("x", "agent")
    recorder, _ = work._recording
    async def yes(_):
        return True

    # A second toolbox plays the user with real input events of the browser.
    async with Toolbox(work.manager.opened()[0].session, approver=yes) as user:
        async def do(tool, name, **more):
            found = await user.run("find_element", {"text": name})
            arguments = {"element_id": found.result["elements"][0]["id"], **more}
            outcome = await user.run(tool, arguments)
            assert outcome.success, outcome.error
            await asyncio.sleep(0.8)

        await do("type_text", "Your name", text="Asha")
        await do("type_text", "Email", text="asha@example.com")
        await do("type_text", "Message", text="Hello")
        await do("click", "Send me a copy")
        await do("click", "Send message")
    assert await work.finish_recording("The message was sent.") == 6
    example = work.learning.list()[0]
    assert [(step["tool"], step["arguments"].get("text")) for step in example.steps] == [
        ("type_text", "Asha"), ("type_text", "[email]"), ("type_text", "Hello"),
        ("click", None), ("click", None), ("finish", None),
    ]
    assert recorder.missed == 0 and work.site.submissions
    assert 'type_text textbox "Your name"' in example.steps[1]["history"][0]
    assert "Form received" in example.steps[-1]["page"]
    for step in example.steps[:-1]:
        assert f"[{step['arguments']['element_id']}]" in step["page"]
    assert "asha@example.com" not in json.dumps(example.steps)
    assert len(samples(example)) == 6


@pytest.mark.browser
async def test_a_demonstration_never_contains_passwords(work):
    await work.start_recording("Show my balance", "agent", f"{work.site.url}/bank")
    tab = await work.manager.opened()[0].session.first_tab()

    async def type_into(name, text):
        await tab.send("Runtime.evaluate", {"expression": f"{name}.focus()"})
        await tab.send("Input.insertText", {"text": text})
        await asyncio.sleep(0.4)

    await type_into("user", "asha")
    await type_into("word", "hunter22")
    await tab.send("Runtime.evaluate", {"expression": "user.focus()"})
    await asyncio.sleep(0.6)
    await work.finish_recording("ok")
    text = json.dumps(work.learning.list()[0].steps)
    assert "hunter22" not in text and "asha" in text and "login step" in text
    assert b"hunter22" not in work.file.read_bytes()


@pytest.mark.browser
async def test_cancelled_demonstrations_leave_nothing(work):
    await work.start_recording("x", "agent", f"{work.site.url}/shop")
    await work.finish_recording(None)
    assert work.learning.list() == []
    work.preferences = Preferences()
    with pytest.raises(MultiverseError):
        await work.start_recording("x", "agent")
    work.script.calls = [DONE]
    work.start("x", "agent")  # the service is free again
    assert (await work.wait()).status == "done"


def example(goal, **more):
    step = {"page": "p", "history": [], "note": "", "tool": "click",
            "arguments": {"element_id": 1}, "outcome": "ok", "success": True}
    return Example(goal, "task", "done", True, [{**step, **more}])


def test_export(tmp_path):
    goals = [f"goal {number}" for number in range(200)]
    done = export([example(goal) for goal in goals] + [example("goal 1")], tmp_path)
    assert done.train + done.check == 200 and 5 <= done.check <= 40
    read = [
        {json.loads(line)["messages"][1]["content"] for line in
         (tmp_path / name).read_text("utf-8").splitlines()} for name in ("train.jsonl", "check.jsonl")
    ]
    assert not read[0] & read[1]
    assert samples(example("x", success=False)) == []


def test_deleting_examples(tmp_path):
    file = tmp_path / "l.sqlite3"
    store = LearningStore(file)
    first, second = store.add(example("zebra")), store.add(example("koala"))
    store.delete([first])
    assert store.get(first) is None and store.get(second).goal == "koala"
    assert b"zebra" not in file.read_bytes()
    store.delete()
    assert store.list() == [] and b"koala" not in file.read_bytes()
    store.close()
    database = sqlite3.connect(file)
    assert database.execute("SELECT count(*) FROM examples").fetchone()[0] == 0
    database.close()


@pytest.mark.parametrize(
    ("old", "new", "harm", "switch"),
    [(30, 31, [], True), (30, 30, [], False), (30, 29, [], False), (30, 40, ["cart 4"], False)],
)
def test_only_a_better_and_safe_model_is_used(old, new, harm, switch):
    def report(passed, harmful=()):
        return Report(["x"] * passed, ["x"] * (50 - passed), list(harmful))

    assert decide("a", "b", report(old), report(new, harm)).switch is switch
    assert not decide("a", "b", report(old), Report(["x"] * 49)).switch  # incomplete


async def test_switching_and_going_back(tmp_path):
    book = ReleaseBook(tmp_path / "r.json")
    assert book.previous is None
    with pytest.raises(MultiverseError):
        await book.compare("a", "a", None)
    book.switched("a")
    book.switched("b")
    assert ReleaseBook(tmp_path / "r.json").previous == "b"
    book.rolled_back()
    assert ReleaseBook(tmp_path / "r.json").previous == "a"


@pytest.mark.browser
async def test_the_comparison_runs_the_held_out_tasks(work, tmp_path, monkeypatch):
    monkeypatch.setattr("multiverse.service.HELD_OUT", HELD_OUT[:2])
    work.script.calls = [DONE]
    news = []
    work.watch(lambda kind, data: news.append(data["done"]) if kind == "compared" else None)
    decision = await work.compare_models("new", ReleaseBook(tmp_path / "r.json"))
    assert news == [1, 2, 3, 4] and (decision.before, decision.after) == (0, 0)
    assert not decision.switch and json.loads((tmp_path / "comparisons.jsonl").read_text())
    work.script.calls = [CLICK, DONE]
    report = await run_tasks(
        [HELD_OUT[2]], Preferences().agent(), transport=httpx.MockTransport(work.script)
    )
    assert report.failed == ["shop 3"] and report.harmful == []  # one mug instead of two
