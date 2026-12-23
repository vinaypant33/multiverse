"""Moves the REAL mouse in visible windows. Only runs when asked to:

    MULTIVERSE_REAL_MOUSE=1    real mouse, scripted positions, no model needed
    MULTIVERSE_REAL_MODEL=1    also runs the test that uses the vision model
"""

import asyncio
import ctypes
import json
import os
from ctypes import wintypes
from dataclasses import replace

import mss
import pytest

from multiverse.profiles import ProfileManager
from multiverse.safety import StopController
from multiverse.tools import Toolbox
from multiverse.vision import VisionSettings
from multiverse.vision.fallback import VisionFallback

from .conftest import Driver, User
from .test_vision_logic import Model

pytestmark = [
    pytest.mark.browser,
    pytest.mark.real_mouse,
    pytest.mark.skipif(os.environ.get("MULTIVERSE_REAL_MOUSE") != "1", reason="uses the real mouse"),
]
HOTKEY = "Ctrl+Alt+F11"  # not the default, so that a running copy is not disturbed


@pytest.fixture
async def desk(site, tmp_path):
    settings, stop, user, model = VisionSettings(stop_hotkey=HOTKEY), StopController(), User(), Model()
    log = tmp_path / "f.jsonl"
    async with ProfileManager(tmp_path) as manager:
        manager.create("test")
        profile = await manager.open("test")
        vision = VisionFallback(settings, stop, log, model)
        async with Toolbox(profile.session, approver=user, stop=stop, vision=vision) as tools:
            driver = Driver(tools, site, user)
            driver.model, driver.session = model, profile.session
            yield driver


async def place(session, left, top, width=1000, height=750):
    tab = await session.first_tab()
    window = await session.connection.send("Browser.getWindowForTarget", {"targetId": tab.id})
    await session.connection.send(
        "Browser.setWindowBounds",
        {
            "windowId": window["windowId"],
            "bounds": {"left": left, "top": top, "width": width, "height": height},
        },
    )
    await asyncio.sleep(0.7)
    return tab


def scale_of(monitor):
    point = wintypes.POINT(monitor["left"] + 100, monitor["top"] + 100)
    user32, shcore = ctypes.WinDLL("user32"), ctypes.WinDLL("shcore")
    user32.MonitorFromPoint.restype = wintypes.HMONITOR
    user32.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
    before = user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
    x, y = wintypes.UINT(), wintypes.UINT()
    handle = wintypes.HMONITOR(user32.MonitorFromPoint(point, 2))
    shcore.GetDpiForMonitor(handle, 0, ctypes.byref(x), ctypes.byref(y))
    user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(before))
    return x.value / 96


async def test_target_outside_the_screen_is_refused(desk):
    await desk.visit("canvas")
    await place(desk.session, -30000, 40)
    desk.model.answers = [(5, 500, "")]
    result = await desk.tools.run("click_by_description", {"description": "Start button"})
    assert result.error.code == "vision_unavailable", result
    assert "outside the screen" in result.error.message, result


async def test_exact_clicks_on_every_monitor(desk):
    with mss.MSS() as screen:
        monitors = screen.monitors[1:]
    for monitor in monitors:
        await desk.visit("canvas")
        scale = scale_of(monitor)
        # The browser places windows in scaled units, not in real pixels.
        left, top = int(monitor["left"] / scale) + 40, int(monitor["top"] / scale) + 40
        tab = await place(desk.session, left, top)
        await tab.send(
            "Runtime.evaluate",
            {"expression": "window.seen=[];addEventListener('click',e=>seen.push("
             "[e.clientX/innerWidth*1000,e.clientY/innerHeight*1000,e.isTrusted]),true)"},
        )
        spots = [(500, 500, "Start"), (700, 650, ""), (300, 700, "Finish")]
        desk.model.answers = list(spots)
        for target in ("Start button", "red circle", "Finish button"):
            result = await desk.tools.run("click_by_description", {"description": target})
            assert result.success and result.method_used == "vision", (monitor, result.error)
        assert (await tab.info()).title == "Canvas Task complete"
        reply = await tab.send(
            "Runtime.evaluate", {"expression": "JSON.stringify([seen,devicePixelRatio])"}
        )
        seen, reported = json.loads(reply["result"]["value"])
        assert reported == scale
        print("monitor", monitor["left"], monitor["top"], "scale", scale)
        for (x, y, trusted), (want_x, want_y, _) in zip(seen, spots, strict=True):
            assert trusted and abs(x - want_x) < 2.5 and abs(y - want_y) < 2.5


async def test_real_keyboard_replaces_text(desk):
    await desk.visit("form")
    field = await desk.find("Full name")
    ref = await desk.tools._context.element(field)
    await desk.ok("type_text", element_id=field, text="old text")

    async def broken(text):
        pass

    ref.page.insert_text = broken
    box = await ref.page.call(ref.frame, "bounds", ref.local_id)
    state = await ref.page.call(ref.frame, "page_state")
    desk.model.answers = [
        ((box["x"] + 40) / state["width"] * 1000, (box["y"] + 8) / state["height"] * 1000, "")
    ]
    result = await desk.tools.run("type_text", {"element_id": field, "text": "Asha नमस्ते 😀 €"})
    assert result.success and result.method_used == "vision", result.error
    assert result.result["value"] == "Asha नमस्ते 😀 €"


async def test_hotkey_stops_a_running_action(desk):
    await desk.visit("canvas")
    waiting = asyncio.create_task(desk.tools.run("wait_for", {"text": "never"}))
    await asyncio.sleep(0.4)
    press = ctypes.WinDLL("user32").keybd_event
    for flags in (0, 2):
        for key in (0x11, 0x12, 0x7A):
            press(key, 0, flags, 0)
    result = await asyncio.wait_for(waiting, 2)
    assert result.error.code == "stopped" and "hotkey" in result.error.message
    desk.tools.stop.resume()
    await desk.ok("read_page")


@pytest.mark.skipif(os.environ.get("MULTIVERSE_REAL_MODEL") != "1", reason="loads the model")
async def test_canvas_task_with_the_real_model(site, tmp_path):
    settings, user = replace(VisionSettings.from_environment(), stop_hotkey=HOTKEY), User()
    async with ProfileManager(tmp_path) as manager:
        manager.create("test")
        profile = await manager.open("test")
        async with Toolbox(
            profile.session, approver=user, vision=settings, fallback_log=tmp_path / "f.jsonl"
        ) as tools:
            driver = Driver(tools, site, user)
            await driver.visit("canvas")
            steps = [
                ("Start button", "Choose the red circle"),
                ("red circle", "Almost done"),
                ("Finish button", "Task complete"),
            ]
            for target, expected in steps:
                result = await tools.run(
                    "click_by_description", {"description": target, "expected_result": expected}
                )
                print(target, result.duration, result.result)
                assert result.success and result.method_used == "vision", result.error
            tab = await profile.session.first_tab()
            assert (await tab.info()).title == "Canvas Task complete"
    print((tmp_path / "f.jsonl").read_text("utf-8"))
