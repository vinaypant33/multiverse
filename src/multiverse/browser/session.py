"""A running browser and its tabs."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from pathlib import Path
from types import TracebackType
from typing import Any
from urllib.parse import urlsplit

from multiverse.browser.cdp import CdpConnection
from multiverse.browser.finder import BrowserInfo
from multiverse.browser.launcher import (
    LaunchedBrowser,
    kill_process_tree,
    launch_browser,
    wait_for_exit,
)
from multiverse.errors import CdpTimeoutError, MultiverseError, NavigationError


@dataclass(frozen=True)
class TabInfo:
    id: str
    title: str
    url: str


def check_url(url: str) -> str:
    """Allow ordinary web addresses only, never javascript: or file: links."""
    if url == "about:blank":
        return url
    try:
        parts = urlsplit(url)
        allowed = parts.scheme in ("http", "https") and bool(parts.hostname)
    except ValueError:
        allowed = False
    if not allowed:
        raise NavigationError("Only http:// and https:// addresses can be opened.")
    return url


def is_browser_dialog(url: str) -> bool:
    """True for the browser's own dialogs, which it reports as if they were tabs."""
    parts = urlsplit(url)
    return parts.scheme in ("chrome", "edge") and any(
        word in (parts.hostname or "") for word in ("dialog", "popup", "bubble")
    )


class Tab:
    """One attached browser tab."""

    def __init__(self, connection: CdpConnection, target_id: str, session_id: str) -> None:
        self.id = target_id
        self._connection = connection
        self.session_id = session_id

    async def send(
        self, method: str, params: dict[str, Any] | None = None, *, timeout: float = 30.0
    ) -> dict[str, Any]:
        return await self._connection.send(
            method, params, session_id=self.session_id, timeout=timeout
        )

    async def info(self) -> TabInfo:
        target = (await self._connection.send("Target.getTargetInfo", {"targetId": self.id}))[
            "targetInfo"
        ]
        return TabInfo(target["targetId"], target["title"], target["url"])

    async def navigate(self, url: str, *, timeout: float = 30.0) -> TabInfo:
        """Open an address and wait until the new page has loaded."""
        check_url(url)
        try:
            async with asyncio.timeout(timeout):
                await self._navigate(url)
                return await self.info()
        except (TimeoutError, CdpTimeoutError) as error:
            await self._stop_loading()
            raise CdpTimeoutError(f"The page did not load within {timeout:g} s.") from error

    async def _stop_loading(self) -> None:
        """Cancel a stuck load, so that the tab can be used again at once."""
        try:
            await self.send("Page.stopLoading", timeout=2)
        except MultiverseError:
            pass  # the original timeout is the error worth reporting

    async def _navigate(self, url: str) -> None:
        await self.send("Page.enable")
        await self.send("Page.setLifecycleEventsEnabled", {"enabled": True})
        frame = (await self.send("Page.getFrameTree"))["frameTree"]["frame"]
        loaded: asyncio.Queue[str] = asyncio.Queue()

        def on_lifecycle(event: dict[str, Any]) -> None:
            if event["name"] == "load" and event["frameId"] == frame["id"]:
                loaded.put_nowait(event["loaderId"])

        unsubscribe = self._connection.on(
            "Page.lifecycleEvent", on_lifecycle, session_id=self.session_id
        )
        navigation = closed = None
        try:
            result = await self.send("Page.navigate", {"url": url})
            if result.get("errorText"):
                raise NavigationError(f"The page could not be opened: {result['errorText']}")
            if "loaderId" not in result:
                return  # a jump within the same page does not load anything
            closed = asyncio.create_task(self._connection.wait_closed())
            while True:
                navigation = asyncio.create_task(loaded.get())
                await asyncio.wait({navigation, closed}, return_when=asyncio.FIRST_COMPLETED)
                if not navigation.done():
                    raise NavigationError("The browser closed while the page was loading.")
                # Ignore a late event from the page we are leaving. A different
                # new loader is accepted, because pages can redirect themselves.
                if navigation.result() != frame["loaderId"]:
                    return
        finally:
            unsubscribe()
            for task in (navigation, closed):
                if task:
                    task.cancel()


class BrowserSession:
    """Owns one browser process and its CDP connection."""

    def __init__(
        self, browser: BrowserInfo, launched: LaunchedBrowser, connection: CdpConnection
    ) -> None:
        self.browser = browser
        self.connection = connection
        self._launched = launched
        self._tabs: dict[str, Tab] = {}
        self._close_lock = asyncio.Lock()
        self._finished = False
        connection.on("Target.detachedFromTarget", self._forget_tab)

    def _forget_tab(self, event: dict[str, Any]) -> None:
        for tab_id, tab in list(self._tabs.items()):
            if tab.session_id == event["sessionId"]:
                del self._tabs[tab_id]

    @classmethod
    async def start(
        cls,
        browser: BrowserInfo,
        user_data_dir: Path,
        *,
        headless: bool = False,
        timeout: float = 30.0,
    ) -> BrowserSession:
        launched = await launch_browser(
            browser, user_data_dir, headless=headless, timeout=timeout
        )
        try:
            connection = await CdpConnection.connect(launched.websocket_url)
        except BaseException:
            kill_process_tree(launched.process)
            raise
        return cls(browser, launched, connection)

    @property
    def port(self) -> int:
        return self._launched.port

    @property
    def process_id(self) -> int:
        return self._launched.process.pid

    async def list_tabs(self) -> list[TabInfo]:
        targets = (await self.connection.send("Target.getTargets"))["targetInfos"]
        return [
            TabInfo(t["targetId"], t["title"], t["url"])
            for t in targets
            if t["type"] == "page" and not is_browser_dialog(t["url"])
        ]

    async def attach(self, tab_id: str) -> Tab:
        if tab_id not in self._tabs:
            result = await self.connection.send(
                "Target.attachToTarget", {"targetId": tab_id, "flatten": True}
            )
            self._tabs.setdefault(tab_id, Tab(self.connection, tab_id, result["sessionId"]))
        return self._tabs[tab_id]

    async def first_tab(self) -> Tab:
        """Return the first tab, creating one if the browser has none."""
        tabs = await self.list_tabs()
        if tabs:
            return await self.attach(tabs[0].id)
        created = await self.connection.send("Target.createTarget", {"url": "about:blank"})
        return await self.attach(created["targetId"])

    async def close(self) -> None:
        """Close normally so logins are saved; force only if that fails."""
        async with self._close_lock:
            if self._finished:
                return
            try:
                if not self.connection.is_closed:
                    try:
                        await self.connection.send("Browser.close", timeout=5)
                    except MultiverseError:
                        pass  # the browser may disconnect before it answers
                await self.connection.close()
                exited = await wait_for_exit(self._launched, 10)
            except BaseException:
                kill_process_tree(self._launched.process)
                raise
            if not exited:
                kill_process_tree(self._launched.process)
                await wait_for_exit(self._launched, 5)
            self._finished = True

    async def __aenter__(self) -> BrowserSession:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self.close()
