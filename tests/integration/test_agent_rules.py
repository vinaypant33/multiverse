"""The agent's rules, with a scripted model instead of a real one."""

import asyncio
import json
import re

import httpx
import pytest

from multiverse.agent import Agent, AgentSettings

pytestmark = pytest.mark.browser


class Script:
    """Plays a language model. An element is given by name and looked up in the prompt."""

    def __init__(self):
        self.calls, self.prompts, self.on_request = [], [], None
        self.verdict = "complete"

    def __call__(self, request):
        if request.method == "GET":
            return httpx.Response(404)
        body = json.loads(request.content)
        prompt = body["messages"][1]["content"]
        if "tools" not in body:
            return self._answer({"content": f"Part: step 1\nVerdict: {self.verdict}"})
        if body["tool_choice"] == "none":
            return self._answer({"content": "Done: -\nMissing: x\nNext: go on"})
        self.last = body["messages"][-1]["content"]
        if "tools" in body:
            self.prompts.append(prompt)
        if self.on_request:
            self.on_request()
        call = self.calls.pop(0) if len(self.calls) > 1 else self.calls[0]
        if isinstance(call, str):
            return self._answer({"content": call})
        name, arguments = call
        arguments = dict(arguments)
        if "element" in arguments:
            wanted = re.escape(arguments.pop("element"))
            found = re.search(rf'\[(\d+)\] \w+ "{wanted}"', prompt.split("<page>")[1])
            arguments["element_id"] = int(found[1])
        function = {"name": name, "arguments": json.dumps(arguments)}
        return self._answer({"content": "", "tool_calls": [{"function": function}]})

    def _answer(self, message):
        return httpx.Response(200, json={"choices": [{"message": message}]})


DONE = ("finish", {"success": True, "answer": "ok"})


@pytest.fixture
async def robot(web):
    script = Script()
    web.questions, web.reply = [], "done"

    async def ask(question):
        web.questions.append(question)
        return web.reply() if callable(web.reply) else web.reply

    async def run(goal, *calls, **limits):
        script.calls = list(calls)
        settings = AgentSettings(**limits)
        transport = httpx.MockTransport(script)
        async with Agent(web.tools, settings, ask=ask, transport=transport) as agent:
            return await agent.run(goal)

    web.run, web.script = run, script
    return web


async def test_a_whole_task_and_what_the_model_is_told(robot):
    await robot.visit("shop")
    result = await robot.run(
        "Buy a mug", ("click", {"element": "Add Red Mug to cart"}), DONE
    )
    assert (result.status, result.answer, len(result.steps)) == ("done", "ok", 2)
    second = robot.script.prompts[1]
    assert 'click button "Add Red Mug to cart" -> ok' in second
    assert 'New: link "Cart (1)"' in second
    assert len(robot.script.prompts) == 2 and second.count("<page>") == 1


async def test_refusal_ends_the_task(robot):
    await robot.visit("inbox")
    result = await robot.run("x", ("click", {"element": "Delete all messages"}), DONE)
    assert result.status == "not_approved" and len(robot.user.questions) == 1
    assert "All messages were deleted" not in await robot.text()


async def test_incomplete_form_is_explained(robot):
    await robot.visit("contact")
    robot.user.answer = True
    result = await robot.run(
        "x",
        ("type_text", {"element": "Your name", "text": "Asha"}),
        ("click", {"element": "Send message"}),
        DONE,
    )
    assert not result.steps[1].success and "Email:" in result.steps[1].outcome
    assert robot.site.submissions == []


async def test_same_step_on_same_page_is_not_repeated(robot):
    await robot.visit("todo")
    result = await robot.run("x", ("scroll", {"direction": "top"}))
    assert result.status == "repeating"
    assert [step.success for step in result.steps] == [True, False, False, False]


async def test_endless_step_is_interrupted_even_if_the_page_changes(robot):
    await robot.visit("shop")
    result = await robot.run("x", ("click", {"element": "Add Red Mug to cart"}))
    assert result.status == "repeating" and len(result.steps) == 12
    assert sum(step.success for step in result.steps) == 9
    assert "time 3 in a row" in robot.script.prompts[3]


async def test_step_and_time_limits(robot):
    await robot.visit("shop")
    click = ("click", {"element": "Add Red Mug to cart"})
    assert (await robot.run("x", click, max_steps=2)).status == "step_limit"
    result = await robot.run("x", click, max_seconds=0.3)
    assert result.status == "time_limit" and len(result.steps) < 4


async def test_waiting_for_the_user_does_not_use_up_the_time(robot):
    await robot.visit("shop")

    async def slow(question):
        await asyncio.sleep(1.5)
        return "Asha"

    robot.script.calls = [("ask_user", {"question": "Which name?"}), DONE]
    async with Agent(
        robot.tools, AgentSettings(max_seconds=1.4), ask=slow,
        transport=httpx.MockTransport(robot.script),
    ) as agent:
        result = await agent.run("x")
    assert result.status == "done" and result.seconds < 1.4
    assert "The user answered: Asha" in robot.script.prompts[1]


async def test_stop_works_while_the_model_thinks(robot):
    await robot.visit("shop")
    robot.script.on_request = lambda: robot.tools.stop.stop("Hotkey.")
    result = await robot.run("x", ("click", {"element": "Add Red Mug to cart"}))
    assert result.status == "stopped" and not any(step.success for step in result.steps)
    robot.script.on_request = None
    robot.tools.stop.resume()
    assert "Cart (0)" in str(await robot.ok("read_page"))


async def test_login_is_left_to_the_user_once(robot):
    await robot.visit("bank")
    result = await robot.run("x", DONE)
    assert result.status == "done" and len(robot.questions) == 1 and "log in" in robot.questions[0]
    robot.reply = None
    result = await robot.run("x", DONE)
    assert result.status == "needs_user" and result.steps == []


async def test_captcha_is_never_continued_past(robot):
    await robot.visit("captcha")
    prompts = len(robot.script.prompts)
    result = await robot.run("x", DONE)
    assert result.status == "needs_user" and len(robot.questions) == 2
    assert len(robot.script.prompts) == prompts


async def test_private_answers_never_reach_the_model(robot):
    await robot.visit("shop")
    robot.reply = "hunter2"
    result = await robot.run("x", ("ask_user", {"question": "What is your password?"}), DONE)
    assert result.status == "done"
    assert "password" not in robot.questions[0]
    assert "hunter2" not in "".join(robot.script.prompts) + str(result.steps)


async def test_unproven_success_is_not_reported_as_done(robot):
    await robot.visit("contact")
    robot.script.verdict = "incomplete"
    result = await robot.run("Send a message", DONE)
    assert result.status == "failed" and "could not be confirmed" in result.answer
    assert not any(step.success for step in result.steps)
    robot.script.verdict = "I think so"
    assert (await robot.run("Send a message", DONE)).status == "failed"


async def test_giving_up_needs_a_second_try(robot):
    await robot.visit("shop")
    result = await robot.run("Find a car", ("finish", {"success": False, "answer": "No car"}))
    assert (result.status, result.answer, len(result.steps)) == ("failed", "No car", 2)


async def test_unsent_text_is_noticed(robot):
    await robot.visit("contact")
    robot.user.answer = True
    fill = ("type_text", {"element": "Your name", "text": "Asha"})
    result = await robot.run("Fill in my name Asha", fill, DONE)
    assert result.status == "done" and 'not sent or saved: "Your name"' in result.answer
    assert [step.success for step in result.steps] == [True, False, False, True]
    await robot.visit("shop")
    search = ("type_text", {"element": "Search products", "text": "mug"})
    result = await robot.run("Search mug", search, ("click", {"element": "Search"}), DONE)
    assert (result.status, result.answer) == ("done", "ok")


async def test_new_tabs_are_followed(robot):
    await robot.visit("popup")
    result = await robot.run("Open it", ("click", {"element": "Open new tab"}), DONE)
    assert result.status == "done" and "(current)" in robot.script.prompts[1]
    assert "/index" in (await robot.ok("read_page"))["url"]


async def test_made_up_details_are_not_typed(robot):
    await robot.visit("contact")
    robot.reply = "asha@example.com"
    result = await robot.run(
        "Write to them. I am Asha.",
        ("type_text", {"element": "Email", "text": "asha.rao@mail.com"}),
        ("ask_user", {"question": "Which email address?"}),
        ("type_text", {"element": "Email", "text": "asha@example.com"}),
        DONE,
    )
    assert [step.success for step in result.steps][:3] == [False, True, True]


async def test_bad_answers_from_the_model(robot):
    await robot.visit("shop")
    result = await robot.run("x", "I would click", ("fly", {}), DONE)
    assert result.status == "done" and "could not be used" in robot.script.last
    assert (await robot.run("x", "Hello")).status == "error"
    result = await robot.run("x", ("click", {"element_id": "abc"}), DONE)
    assert result.status == "done" and "FAILED" in result.steps[0].outcome


async def test_offline_model_and_empty_goal(robot):
    def offline(request):
        raise httpx.ConnectError("refused")

    async with Agent(robot.tools, transport=httpx.MockTransport(offline)) as agent:
        result = await agent.run("x")
        assert result.status == "error" and "not running" in result.answer
        with pytest.raises(ValueError):
            await agent.run("  ")
