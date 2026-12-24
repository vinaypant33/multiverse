"""A small API for other programs on this computer, such as Worktown.

Every request needs the secret token from the data folder. Requests that come
from a web page are refused, even with a token.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import secrets
import threading
from collections.abc import Awaitable, Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from multiverse.config import data_dir
from multiverse.errors import MultiverseError
from multiverse.service import BusyError, Service

logger = logging.getLogger(__name__)

_LARGEST = 100_000
_WAIT = 10.0


def read_token(file: Path | None = None) -> str:
    """The token, made on first use. Only this Windows user can read the folder."""
    file = file or data_dir() / "api_token.txt"
    try:
        token = file.read_text("ascii").strip()
        if len(token) >= 32:
            return token
    except (OSError, UnicodeDecodeError):
        pass
    file.parent.mkdir(parents=True, exist_ok=True)
    token = secrets.token_urlsafe(32)
    with os.fdopen(os.open(file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as stream:
        stream.write(token)
    return token


class _Problem(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


class ApiServer:
    def __init__(self, service: Service, port: int, token: str) -> None:
        self._service, self._token = service, token
        self._loop = asyncio.get_running_loop()
        try:
            self._server = ThreadingHTTPServer(("127.0.0.1", port), self._handler())
        except OSError as error:
            raise MultiverseError(f"Port {port} is used by another program.") from error
        self._server.daemon_threads = True
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    @property
    def port(self) -> int:
        return self._server.server_port

    def start(self) -> None:
        self._thread.start()

    def close(self) -> None:
        if self._thread.is_alive():
            self._server.shutdown()
        self._server.server_close()

    # What each address does. All of this runs in the loop of the service.

    async def _start(self, body: dict[str, Any]) -> tuple[int, Any]:
        goal, profile = body.get("goal"), body.get("profile", "agent")
        source, url = body.get("source", "worktown"), body.get("url", "")
        if not all(isinstance(value, str) for value in (goal, profile, source, url)):
            raise _Problem(400, "goal, profile, source and url must be text.")
        if source in ("app", "voice") or not re.fullmatch(r"[\w .-]{1,40}", source):
            raise _Problem(400, "This source name is not allowed.")
        return 202, {"task_id": self._service.start(goal[:4000], profile, source, url)}

    async def _task(self, number: int) -> tuple[int, Any]:
        record = self._service.history.get(number)
        if record is None:
            raise _Problem(404, "There is no such task.")
        waiting = [item.to_dict() for item in self._service.questions() if item.task_id == number]
        return 200, {
            **record.to_dict(), "steps": self._service.history.steps(number), "waiting": waiting,
        }

    async def _stop(self, number: int) -> tuple[int, Any]:
        if self._service.current != number:
            raise _Problem(409, "This task is not running.")
        return 200, {"stopped": self._service.stop("Stopped by another program.")}

    async def _approvals(self) -> tuple[int, Any]:
        return 200, {"waiting": [item.to_dict() for item in self._service.questions()]}

    async def _answer(self, number: int, body: dict[str, Any]) -> tuple[int, Any]:
        question = next((item for item in self._service.questions() if item.id == number), None)
        if question is None:
            raise _Problem(404, "This question is not open any more.")
        if question.kind == "approval":
            if not isinstance(body.get("allow"), bool):
                raise _Problem(400, 'Send {"allow": true} or {"allow": false}.')
            return 200, {"accepted": self._service.answer(number, body["allow"])}
        if not isinstance(body.get("answer"), str):
            raise _Problem(400, 'Send {"answer": "text"}.')
        return 200, {"accepted": self._service.answer(number, body["answer"][:4000])}

    def _route(self, method: str, path: str, body: dict[str, Any]) -> Awaitable[tuple[int, Any]]:
        parts = path.strip("/").split("/")
        match (method, *parts):
            case ("POST", "tasks"):
                return self._start(body)
            case ("GET", "tasks", number) if number.isdecimal():
                return self._task(int(number))
            case ("POST", "tasks", number, "stop") if number.isdecimal():
                return self._stop(int(number))
            case ("GET", "approvals"):
                return self._approvals()
            case ("POST", "approvals", number) if number.isdecimal():
                return self._answer(int(number), body)
        raise _Problem(404, "This address does not exist.")

    def _handler(self) -> type[BaseHTTPRequestHandler]:
        api = self

        class Handler(BaseHTTPRequestHandler):
            timeout = 15

            def do_GET(self) -> None:
                self._reply(lambda: api._route("GET", self.path, {}))

            def do_POST(self) -> None:
                self._reply(lambda: api._route("POST", self.path, self._body()))

            def _check(self) -> None:
                host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
                if host not in ("127.0.0.1", "localhost") or self.headers.get("Origin"):
                    raise _Problem(403, "Web pages may not use this address.")
                given = (self.headers.get("Authorization") or "").encode("utf-8", "replace")
                if not secrets.compare_digest(given, f"Bearer {api._token}".encode()):
                    raise _Problem(401, "The token is missing or wrong.")

            def _body(self) -> dict[str, Any]:
                length = self.headers.get("Content-Length", "0")
                if not length.isdecimal() or int(length) > _LARGEST:
                    raise _Problem(413, "The request is too large.")
                try:
                    body = json.loads(self.rfile.read(int(length)) or b"{}")
                except ValueError as error:
                    raise _Problem(400, "The request is not valid JSON.") from error
                if not isinstance(body, dict):
                    raise _Problem(400, "The request must be a JSON object.")
                return body

            def _reply(self, work: Callable[[], Awaitable[tuple[int, Any]]]) -> None:
                try:
                    self._check()
                    running = asyncio.run_coroutine_threadsafe(work(), api._loop)
                    status, answer = running.result(_WAIT)
                except _Problem as error:
                    status, answer = error.status, {"error": str(error)}
                except BusyError as error:
                    status, answer = 409, {"error": str(error)}
                except (MultiverseError, ValueError) as error:
                    status, answer = 400, {"error": str(error)}
                except Exception:
                    logger.exception("An API request failed.")
                    status, answer = 500, {"error": "The request failed unexpectedly."}
                data = json.dumps(answer, ensure_ascii=False).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, format: str, *args: object) -> None:
                pass

        return Handler
