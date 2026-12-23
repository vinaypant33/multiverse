import asyncio
import json
from contextlib import asynccontextmanager

import pytest
from websockets.asyncio.server import serve

from multiverse.browser.cdp import CdpConnection
from multiverse.errors import CdpDisconnectedError, CdpError, CdpTimeoutError


@asynccontextmanager
async def connected(handler):
    async with serve(handler, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        connection = await CdpConnection.connect(f"ws://127.0.0.1:{port}")
        try:
            yield connection
        finally:
            await connection.close()


async def test_out_of_order_answers_reach_the_right_caller():
    async def handler(socket):
        first = json.loads(await socket.recv())
        second = json.loads(await socket.recv())
        for message in (second, first):
            await socket.send(
                json.dumps({"id": message["id"], "result": {"echo": message["method"]}})
            )
        await socket.wait_closed()

    async with connected(handler) as connection:
        results = await asyncio.gather(connection.send("A.one"), connection.send("B.two"))
    assert results == [{"echo": "A.one"}, {"echo": "B.two"}]


async def test_browser_error_is_raised():
    async def handler(socket):
        message = json.loads(await socket.recv())
        await socket.send(
            json.dumps({"id": message["id"], "error": {"code": -32601, "message": "no"}})
        )
        await socket.wait_closed()

    async with connected(handler) as connection:
        with pytest.raises(CdpError) as caught:
            await connection.send("Bad.method")
    assert caught.value.code == -32601


async def test_timeout_and_late_answer_do_not_break_the_connection():
    async def handler(socket):
        late = json.loads(await socket.recv())
        current = json.loads(await socket.recv())
        await socket.send(json.dumps({"id": late["id"], "result": {"late": True}}))
        await socket.send(json.dumps({"id": current["id"], "result": {"ok": True}}))
        await socket.wait_closed()

    async with connected(handler) as connection:
        with pytest.raises(CdpTimeoutError):
            await connection.send("Slow.one", timeout=0.05)
        assert await connection.send("Fast.two") == {"ok": True}


async def test_disconnect_fails_waiting_and_later_commands():
    async def handler(socket):
        await socket.recv()
        await socket.close()

    async with connected(handler) as connection:
        with pytest.raises(CdpDisconnectedError):
            await connection.send("Any.command", timeout=5)
        await asyncio.wait_for(connection.wait_closed(), 5)
        with pytest.raises(CdpDisconnectedError):
            await connection.send("Any.command")


async def test_events_are_routed_by_session_and_survive_bad_input():
    async def handler(socket):
        await socket.send("not json")
        await socket.send("[]")
        for session in ("one", "two"):
            await socket.send(
                json.dumps({"method": "X.event", "params": {"s": session}, "sessionId": session})
            )
        message = json.loads(await socket.recv())
        await socket.send(json.dumps({"id": message["id"], "result": {}}))
        message = json.loads(await socket.recv())
        await socket.send(json.dumps({"method": "X.event", "params": {}, "sessionId": "two"}))
        await socket.send(json.dumps({"id": message["id"], "result": {}}))
        await socket.wait_closed()

    seen, seen_async = [], []

    def broken(_):
        raise RuntimeError("handler bug")

    async def slow(event):
        seen_async.append(event)

    async with connected(handler) as connection:
        connection.on("X.event", broken, session_id="two")
        unsubscribe = connection.on("X.event", seen.append, session_id="two")
        connection.on("X.event", slow, session_id="two")
        await connection.send("Sync.one")
        unsubscribe()
        await connection.send("Sync.two")
        await asyncio.sleep(0)
    assert seen == [{"s": "two"}]
    assert seen_async == [{"s": "two"}, {}]


async def test_connecting_to_nothing_fails_clearly():
    with pytest.raises(CdpDisconnectedError):
        await CdpConnection.connect("ws://127.0.0.1:1/none", timeout=3)
