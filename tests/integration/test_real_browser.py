"""These tests start the installed browsers without showing windows."""

import asyncio
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from multiverse.errors import (
    BrowserLaunchError,
    CdpTimeoutError,
    NavigationError,
    ProfileInUseError,
)
from multiverse.profiles import ProfileManager

pytestmark = pytest.mark.browser


class Pages(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/slow":
            self.server.release.wait(10)
        body = {
            "/redirect": b"<script>location.replace('/done')</script>",
            "/done": b"<title>Done</title>",
        }.get(self.path, b"<title>Local page</title>")
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except OSError:
            pass

    def log_message(self, *args):
        pass


@pytest.fixture
def pages():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Pages)
    server.release = threading.Event()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.release.set()
    server.shutdown()
    server.server_close()


@pytest.fixture
async def manager(tmp_path):
    async with ProfileManager(tmp_path) as manager:
        yield manager


async def cookies(profile):
    result = await profile.session.connection.send("Storage.getCookies")
    return {cookie["name"]: cookie["value"] for cookie in result["cookies"]}


@pytest.mark.parametrize("browser", ["chrome", "edge"])
async def test_two_profiles_are_separate_and_keep_their_logins(manager, pages, browser):
    names = ("one", "two")
    for name in names:
        manager.create(name, browser)
    one, two = await asyncio.gather(*(manager.open(name, headless=True) for name in names))
    assert one.session.process_id != two.session.process_id
    assert one.session.port != two.session.port
    assert all(profile.is_open for profile in manager.list())

    page = await (await one.session.first_tab()).navigate(pages + "/")
    assert (page.title, page.url) == ("Local page", pages + "/")
    cookie = {"name": "login", "value": "yes", "url": pages, "expires": 4102444800}
    await one.session.connection.send("Storage.setCookies", {"cookies": [cookie]})
    assert await cookies(one) == {"login": "yes"}
    assert await cookies(two) == {}

    await manager.close_all()
    assert not any(profile.is_open for profile in manager.list())
    again = await manager.open("one", headless=True)
    assert await cookies(again) == {"login": "yes"}
    await manager.close("one")
    await manager.close("one")
    for name in names:
        await manager.delete(name, confirm=True)
    assert manager.list() == []


async def test_same_profile_cannot_open_twice(manager, tmp_path):
    manager.create("only")
    results = await asyncio.gather(
        manager.open("only", headless=True),
        manager.open("ONLY", headless=True),
        return_exceptions=True,
    )
    assert sum(isinstance(result, ProfileInUseError) for result in results) == 1
    other = ProfileManager(tmp_path)
    with pytest.raises(ProfileInUseError):
        await other.open("only", headless=True)
    with pytest.raises(ProfileInUseError):
        await other.close("only")
    with pytest.raises(ProfileInUseError):
        await manager.delete("only", confirm=True)


async def test_control_port_is_local_only(manager):
    manager.create("local")
    profile = await manager.open("local", headless=True)
    output = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True)
    output6 = subprocess.run(["netstat", "-ano", "-p", "TCPv6"], capture_output=True, text=True)
    suffix = f":{profile.session.port}"
    rows = [line.split() for line in (output.stdout + output6.stdout).splitlines()]
    listening = {
        row[1] for row in rows if len(row) >= 5 and row[1].endswith(suffix) and row[-2] == "LISTENING"
    }
    assert listening == {f"127.0.0.1{suffix}"}


@pytest.mark.parametrize("how", ["closed", "crashed"])
async def test_profile_is_released_when_the_browser_disappears(manager, how):
    manager.create("gone")
    profile = await manager.open("gone", headless=True)
    if how == "closed":
        await profile.session.connection.send("Browser.close")
    else:
        subprocess.run(
            ["taskkill", "/PID", str(profile.session.process_id), "/T", "/F"], capture_output=True
        )
    await asyncio.wait_for(profile.wait_closed(), 20)
    assert not manager.get("gone").is_open
    assert (await manager.open("gone", headless=True)).is_open


async def test_navigation_results(manager, pages):
    manager.create("nav")
    tab = await (await manager.open("nav", headless=True)).session.first_tab()
    await tab.navigate(pages + "/")
    assert (await tab.navigate(pages + "/#part")).url == pages + "/#part"
    await tab.navigate(pages + "/redirect")
    with pytest.raises(CdpTimeoutError):
        await tab.navigate(pages + "/slow", timeout=0.5)
    started = time.monotonic()
    with pytest.raises(NavigationError):
        await tab.navigate("http://127.0.0.1:1/")
    assert (await tab.navigate(pages + "/done")).title == "Done"
    assert time.monotonic() - started < 5, "a timed-out page must not block the tab"


async def test_failed_start_leaves_nothing_behind(manager):
    manager.create("retry")
    with pytest.raises(BrowserLaunchError):
        await manager.open("retry", headless=True, timeout=0)
    for _ in range(100):
        if not manager.get("retry").is_open:
            break
        await asyncio.sleep(0.1)
    assert (await manager.open("retry", headless=True)).is_open
