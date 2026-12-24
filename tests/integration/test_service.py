"""Tasks from the app, from voice and from another program, with a scripted model."""

import asyncio
import json
import urllib.error
import urllib.request

import httpx
import pytest

from multiverse.api import ApiServer, read_token
from multiverse.history import HistoryStore
from multiverse.preferences import Preferences
from multiverse.profiles import ProfileManager
from multiverse.service import BusyError, Service, SpokenHelper, VoiceBridge

from .test_agent_rules import DONE, Script

pytestmark = pytest.mark.browser
DELETE = ("click", {"element": "Delete all messages"})


class Setup:
    def __init__(self, service, script, site, api):
        self.service, self.script, self.site, self.api = service, script, site, api
        self.events = []
        service.watch(lambda kind, data: self.events.append((kind, data)))

    def play(self, *calls):
        self.script.calls = list(calls)

    async def until(self, ready):
        async with asyncio.timeout(20):
            while not (found := ready()):
                await asyncio.sleep(0.02)
        return found

    async def call(self, method, path, body=None, **headers):
        """A real request over the network, as another program would send it."""
        headers = {"Authorization": f"Bearer {self.token}", **headers}

        def send():
            request = urllib.request.Request(
                f"http://127.0.0.1:{self.api.port}{path}", method=method, headers=headers,
                data=json.dumps(body or {}).encode() if method == "POST" else None,
            )
            try:
                with urllib.request.urlopen(request, timeout=10) as response:
                    return response.status, json.load(response)
            except urllib.error.HTTPError as error:
                return error.code, json.load(error)

        return await asyncio.to_thread(send)


@pytest.fixture
async def setup(site, tmp_path):
    script = Script()
    history = HistoryStore(tmp_path / "history.sqlite3")
    async with ProfileManager(tmp_path) as manager:
        manager.create("agent")
        service = Service(
            manager, history, Preferences(), headless=True, transport=httpx.MockTransport(script)
        )
        token = read_token(tmp_path / "token.txt")
        api = ApiServer(service, 0, token)
        api.start()
        setup = Setup(service, script, site, api)
        setup.token, setup.token_file = token, tmp_path / "token.txt"
        yield setup
        await asyncio.to_thread(api.close)
        await service.close()
    history.close()


async def test_tasks_from_the_app_and_worktown_are_both_in_the_history(setup):
    page = f"{setup.site.url}/shop"
    setup.play(DONE)
    first = setup.service.start("From the app", "agent", "app", page)
    assert (await setup.service.wait()).status == "done"
    status, answer = await setup.call("POST", "/tasks", {"goal": "From Worktown", "url": page})
    assert status == 202
    await setup.service.wait()
    status, task = await setup.call("GET", f"/tasks/{answer['task_id']}")
    assert (status, task["status"], task["answer"], task["source"]) == (
        200, "done", "ok", "worktown"
    )
    assert task["steps"][-1]["tool"] == "finish"
    assert [(item.id, item.source, item.status) for item in setup.service.history.list()] == [
        (answer["task_id"], "worktown", "done"), (first, "app", "done"),
    ]
    assert [kind for kind, _ in setup.events] == ["started", "step", "finished"] * 2


@pytest.mark.parametrize("allow", [True, False])
async def test_approval_over_the_api(setup, allow):
    setup.play(DELETE, DONE)
    _, answer = await setup.call(
        "POST", "/tasks", {"goal": "Delete all", "url": f"{setup.site.url}/inbox"}
    )
    question = await setup.until(setup.service.questions)
    _, task = await setup.call("GET", f"/tasks/{answer['task_id']}")
    assert task["waiting"][0]["id"] == question[0].id and "Delete" in task["waiting"][0]["text"]
    # anything that is not a real true or false is refused, and nothing happens
    status, _ = await setup.call("POST", f"/approvals/{question[0].id}", {"allow": "yes"})
    assert status == 400 and setup.service.questions()
    status, _ = await setup.call("POST", f"/approvals/{question[0].id}", {"allow": allow})
    assert status == 200
    result = await setup.service.wait()
    assert result.status == ("done" if allow else "not_approved")
    status, _ = await setup.call("POST", f"/approvals/{question[0].id}", {"allow": True})
    assert status == 404  # it cannot be answered twice


async def test_the_api_refuses_strangers(setup):
    for headers in ({"Authorization": "Bearer wrong"}, {"Authorization": ""}):
        assert (await setup.call("GET", "/approvals", **headers))[0] == 401
    assert (await setup.call("GET", "/approvals", Origin="https://evil.example"))[0] == 403
    assert (await setup.call("GET", "/approvals", Host="evil.example"))[0] == 403
    assert (await setup.call("GET", "/approvals"))[0] == 200
    assert setup.api._server.server_address[0] == "127.0.0.1"
    assert read_token(setup.token_file) == setup.token and len(setup.token) >= 32


async def test_wrong_requests_are_explained(setup):
    for path, body, status in (
        ("/tasks", {}, 400), ("/tasks", {"goal": " "}, 400), ("/nothing", {}, 404),
        ("/tasks", {"goal": "x", "profile": "missing"}, 400),
        ("/tasks", {"goal": "x", "source": "app"}, 400), ("/tasks/1/stop", {}, 409),
    ):
        answer = await setup.call("POST", path, body)
        assert answer[0] == status and answer[1]["error"], (path, body, answer)
    assert (await setup.call("GET", "/tasks/99"))[0] == 404
    assert setup.service.history.list() == []


async def test_stop_ends_a_task_that_waits_for_an_answer(setup):
    setup.play(DELETE, DONE)
    number = setup.service.start("x", "agent", "app", f"{setup.site.url}/inbox")
    await setup.until(setup.service.questions)
    with pytest.raises(BusyError):
        setup.service.start("another", "agent")
    assert (await setup.call("POST", "/tasks", {"goal": "another"}))[0] == 409
    assert (await setup.call("POST", f"/tasks/{number}/stop"))[1] == {"stopped": True}
    result = await asyncio.wait_for(setup.service.wait(), 3)
    assert result.status == "stopped" and setup.service.questions() == []
    assert setup.service.history.get(number).status == "stopped"
    assert setup.service.current is None and not setup.service.stop()


async def test_pause_holds_the_task_until_it_goes_on(setup):
    setup.play(("scroll", {"direction": "bottom"}), DONE)
    setup.script.on_request = lambda: setup.service.pause()
    setup.service.start("x", "agent", "app", f"{setup.site.url}/article")
    await setup.until(lambda: setup.service.is_paused)
    setup.script.on_request = None
    await asyncio.sleep(0.7)
    assert setup.service.current and len(setup.script.prompts) == 1
    setup.service.resume()
    assert (await asyncio.wait_for(setup.service.wait(), 10)).status == "done"


async def test_a_spoken_task_can_be_answered_by_voice_or_on_screen(setup):
    bridge = VoiceBridge(setup.service, lambda: "agent")
    never = asyncio.Event()

    async def yes(request):
        return True

    async def silence(_):
        await never.wait()

    page = f"{setup.site.url}/inbox"
    setup.play(DONE)
    setup.service.start("open", "agent", "app", page)
    await setup.service.wait()
    setup.play(DELETE, DONE)
    setup.service.helper = SpokenHelper(yes, silence)
    assert (await bridge.run("Delete all")).status == "done"
    assert setup.service.history.list()[0].source == "voice"

    setup.play(DONE)
    setup.service.start("open", "agent", "app", page)
    await setup.service.wait()
    setup.play(DELETE, DONE)
    setup.service.helper = SpokenHelper(silence, silence)
    task = asyncio.create_task(bridge.run("Delete all"))
    question = await setup.until(setup.service.questions)
    setup.service.answer(question[0].id, False)
    assert (await task).status == "not_approved"


async def test_a_missing_model_server_is_reported(setup):
    def refuse(request):
        raise httpx.ConnectError("no")

    setup.service._transport = httpx.MockTransport(refuse)
    setup.service.start("x", "agent")
    result = await setup.service.wait()
    assert result.status == "error" and "LM Studio" in result.answer
