"""One tab seen as a page: its frames, scripts, dialogs and loading state."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from multiverse import js
from multiverse.browser.session import BrowserSession, Tab
from multiverse.errors import CdpError, FrameGoneError, MultiverseError

_WORLD = "multiverse"
_MAX_FRAMES = 25
# Input may wait behind a dialog while the user decides what to answer.
_INPUT_TIMEOUT = 180.0


@dataclass(frozen=True)
class Dialog:
    type: str
    message: str


DialogHandler = Callable[[Dialog], Awaitable[bool]]


@dataclass(frozen=True)
class Frame:
    id: str
    loader_id: str
    session_id: str
    parent: Frame | None


@dataclass(frozen=True)
class FramePoint:
    x: float
    y: float
    visible: bool = True
    on_screen: bool = True
    reachable: bool = True


class Page:
    """Runs the prewritten snippets in every frame of one tab."""

    def __init__(self, session: BrowserSession, tab: Tab, answer: DialogHandler) -> None:
        self.tab = tab
        self.dialogs: list[Dialog] = []
        self.navigations = 0
        self.loading = False
        self._connection = session.connection
        self._answer = answer
        self._child_sessions: dict[str, tuple[str, str]] = {}  # session: (frame, parent session)
        self._contexts: dict[tuple[str, str, str], int] = {}
        self._subscriptions: list[Callable[[], None]] = []
        self._watches_user = False

    async def start(self) -> None:
        self._on("Page.javascriptDialogOpening", self._dialog_opened)
        self._on("Page.frameNavigated", self._navigated)
        self._on("Page.navigatedWithinDocument", self._navigated_within)
        self._on("Page.frameStartedLoading", self._started_loading)
        self._on("Page.frameStoppedLoading", self._stopped_loading)
        await self._start_session(self.tab.session_id)
        # Lets fields keep the focus even when the window is not in front.
        await self.tab.send("Emulation.setFocusEmulationEnabled", {"enabled": True})

    def stop(self) -> None:
        for unsubscribe in self._subscriptions:
            unsubscribe()
        self._subscriptions.clear()

    def _on(self, method: str, handler: Callable[..., Any], session_id: str | None = None) -> None:
        self._subscriptions.append(
            self._connection.on(method, handler, session_id=session_id or self.tab.session_id)
        )

    async def _start_session(self, session_id: str) -> None:
        async def attached(event: dict[str, Any]) -> None:
            if event["targetInfo"]["type"] != "iframe":
                return
            child = event["sessionId"]
            self._child_sessions[child] = (event["targetInfo"]["targetId"], session_id)
            try:
                await self._start_session(child)
            except MultiverseError:
                self._child_sessions.pop(child, None)  # the frame has already gone

        def detached(event: dict[str, Any]) -> None:
            self._child_sessions.pop(event["sessionId"], None)

        self._on("Target.attachedToTarget", attached, session_id)
        self._on("Target.detachedFromTarget", detached, session_id)
        await self._send(session_id, "Page.enable")
        await self._send(
            session_id,
            "Target.setAutoAttach",
            {"autoAttach": True, "waitForDebuggerOnStart": False, "flatten": True},
        )

    async def _send(
        self, session_id: str, method: str, params: dict[str, Any] | None = None, timeout: float = 30
    ) -> dict[str, Any]:
        return await self._connection.send(method, params, session_id=session_id, timeout=timeout)

    # Events

    def _is_main(self, frame_id: str) -> bool:
        return frame_id == self.tab.id

    def _navigated(self, event: dict[str, Any]) -> None:
        if self._is_main(event["frame"]["id"]):
            self.navigations += 1

    def _navigated_within(self, event: dict[str, Any]) -> None:
        if self._is_main(event["frameId"]):
            self.navigations += 1

    def _started_loading(self, event: dict[str, Any]) -> None:
        if self._is_main(event["frameId"]):
            self.loading = True

    def _stopped_loading(self, event: dict[str, Any]) -> None:
        if self._is_main(event["frameId"]):
            self.loading = False

    async def _dialog_opened(self, event: dict[str, Any]) -> None:
        dialog = Dialog(event["type"], event["message"])
        self.dialogs.append(dialog)
        accept = False
        try:
            accept = await self._answer(dialog)
        finally:
            try:
                await self.tab.send("Page.handleJavaScriptDialog", {"accept": accept})
            except CdpError:
                pass  # the user already answered it in the browser

    async def settle(self, timeout: float = 15.0) -> bool:
        """Wait while the page is loading. False if it is still loading."""
        try:
            async with asyncio.timeout(timeout):
                while self.loading:
                    await asyncio.sleep(0.05)
        except TimeoutError:
            return False
        return True

    # Frames and scripts

    async def frames(self) -> list[Frame]:
        """All frames, parents before children."""
        found: dict[str, Frame] = {}

        async def add(session_id: str, parent: Frame | None) -> None:
            tree = (await self._send(session_id, "Page.getFrameTree"))["frameTree"]
            pending = [(tree, parent)]
            while pending:
                node, owner = pending.pop(0)
                raw = node["frame"]
                frame = Frame(raw["id"], raw["loaderId"], session_id, owner)
                found[frame.id] = frame
                pending += [(child, frame) for child in node.get("childFrames", [])]

        await add(self.tab.session_id, None)
        waiting = dict(self._child_sessions)
        while waiting:
            progress = False
            for session_id, (frame_id, parent_session) in list(waiting.items()):
                if parent_session in waiting:
                    continue
                progress = True
                del waiting[session_id]
                try:
                    parent = await self._parent_frame(frame_id, parent_session, found)
                    await add(session_id, parent)
                except MultiverseError:
                    continue  # frames can disappear at any moment
            if not progress:
                break
        return list(found.values())[:_MAX_FRAMES]

    async def _parent_frame(
        self, frame_id: str, parent_session: str, found: dict[str, Frame]
    ) -> Frame:
        """Find which known frame contains the <iframe> of a separate process."""
        owner = await self._send(parent_session, "DOM.getFrameOwner", {"frameId": frame_id})
        for frame in found.values():
            if frame.session_id != parent_session:
                continue
            try:
                await self._send(
                    parent_session,
                    "DOM.resolveNode",
                    {
                        "backendNodeId": owner["backendNodeId"],
                        "executionContextId": await self._context(frame),
                    },
                )
                return frame
            except CdpError:
                continue  # the node belongs to another document
        raise FrameGoneError("A frame of the page has gone.")

    async def main_frame(self) -> Frame:
        raw = (await self.tab.send("Page.getFrameTree"))["frameTree"]["frame"]
        return Frame(raw["id"], raw["loaderId"], self.tab.session_id, None)

    async def _context(self, frame: Frame) -> int:
        key = (frame.session_id, frame.id, frame.loader_id)
        if key not in self._contexts:
            created = await self._send(
                frame.session_id,
                "Page.createIsolatedWorld",
                {"frameId": frame.id, "worldName": _WORLD},
            )
            context = created["executionContextId"]
            await self._run(frame.session_id, "library", (), {"executionContextId": context})
            self._contexts = {k: v for k, v in self._contexts.items() if k[:2] != key[:2]}
            self._contexts[key] = context
        return self._contexts[key]

    async def call(self, frame: Frame, snippet: str, *arguments: Any) -> Any:
        """Run a snippet in a frame and return its JSON result."""
        try:
            context = await self._context(frame)
            return await self._run(
                frame.session_id, snippet, arguments, {"executionContextId": context}
            )
        except CdpError as error:
            self._contexts.pop((frame.session_id, frame.id, frame.loader_id), None)
            raise FrameGoneError("The page changed before the action finished.") from error

    async def _run(
        self, session_id: str, snippet: str, arguments: tuple[Any, ...], target: dict[str, Any]
    ) -> Any:
        outcome = await self._send(
            session_id,
            "Runtime.callFunctionOn",
            {
                "functionDeclaration": js.load(snippet),
                "arguments": [{"value": argument} for argument in arguments],
                "returnByValue": True,
                "awaitPromise": True,
                **target,
            },
            _INPUT_TIMEOUT,
        )
        if "exceptionDetails" in outcome:
            details = outcome["exceptionDetails"]
            # The text may quote page content, so only the position is reported.
            raise MultiverseError(
                f"The snippet '{snippet}' failed at line {details.get('lineNumber', 0) + 1}."
            )
        return outcome["result"].get("value")

    async def watch_user(self, on_action: Callable[[dict[str, Any]], None]) -> None:
        """Report clicks and typing of the user, also just before a page changes."""
        if not self._watches_user:
            def called(event: dict[str, Any]) -> None:
                if event["name"] == "multiverseRecord":
                    on_action(json.loads(event["payload"]))

            self._on("Runtime.bindingCalled", called)
            # Only the isolated world gets this function, so the page cannot call it.
            await self.tab.send(
                "Runtime.addBinding",
                {"name": "multiverseRecord", "executionContextName": _WORLD},
            )
            self._watches_user = True
        for frame in await self.frames():
            await self.call(frame, "record")

    async def to_viewport(self, frame: Frame, x: float, y: float) -> FramePoint:
        """Convert a point inside a frame to a point in the browser tab."""
        visible = on_screen = reachable = True
        current = frame
        while current.parent is not None:
            parent = current.parent
            try:
                owner = await self._send(
                    parent.session_id, "DOM.getFrameOwner", {"frameId": current.id}
                )
                node = await self._send(
                    parent.session_id,
                    "DOM.resolveNode",
                    {
                        "backendNodeId": owner["backendNodeId"],
                        "executionContextId": await self._context(parent),
                    },
                )
                point = await self._run(
                    parent.session_id, "frame_point", (x, y), {"objectId": node["object"]["objectId"]}
                )
            except CdpError as error:
                raise FrameGoneError("A frame of the page has gone.") from error
            x, y = point["x"], point["y"]
            visible = visible and point["visible"]
            on_screen = on_screen and point["on_screen"]
            reachable = reachable and point["reachable"]
            current = parent
        return FramePoint(x, y, visible, on_screen, reachable)

    # Real input events, sent through the browser

    async def click_at(self, x: float, y: float) -> None:
        base = {"x": x, "y": y, "button": "left", "clickCount": 1}
        await self._input("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": x, "y": y})
        await self._input("Input.dispatchMouseEvent", {"type": "mousePressed", "buttons": 1, **base})
        await self._input("Input.dispatchMouseEvent", {"type": "mouseReleased", **base})

    async def insert_text(self, text: str) -> None:
        await self._input("Input.insertText", {"text": text})

    async def key(
        self,
        key: str,
        code: str,
        number: int,
        text: str = "",
        modifiers: int = 0,
        commands: tuple[str, ...] = (),
    ) -> None:
        base = {
            "key": key,
            "code": code,
            "windowsVirtualKeyCode": number,
            "modifiers": modifiers,
        }
        down: dict[str, Any] = {"type": "keyDown" if text else "rawKeyDown", **base}
        if text:
            down["text"] = text
        if commands:
            down["commands"] = list(commands)
        await self._input("Input.dispatchKeyEvent", down)
        await self._input("Input.dispatchKeyEvent", {"type": "keyUp", **base})

    async def _input(self, method: str, params: dict[str, Any]) -> None:
        await self.tab.send(method, params, timeout=_INPUT_TIMEOUT)
