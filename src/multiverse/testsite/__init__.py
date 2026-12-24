"""Local pages for tests, demos and practice. Nothing here uses the internet."""

from __future__ import annotations

import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from types import TracebackType
from urllib.parse import parse_qs, urlsplit


# Ports that Chrome and Edge refuse to open, because other services use them.
_REFUSED_PORTS = {
    1719, 1720, 1723, 2049, 3659, 4045, 4190, 5060, 5061, 6000, 6566, *range(6665, 6670), 6679,
    6697, 10080,
}


class _Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), _Handler)
        while self.server_port in _REFUSED_PORTS:
            self.server_close()
            super().__init__(("127.0.0.1", 0), _Handler)
        self.submissions: list[dict[str, str]] = []


class _Handler(BaseHTTPRequestHandler):
    server: _Server

    def do_GET(self) -> None:
        address = urlsplit(self.path)
        query = parse_qs(address.query)
        if "delay" in query:
            time.sleep(min(float(query["delay"][0]), 5))
        name = address.path.strip("/") or "index"
        page = files(__name__).joinpath("pages", f"{name}.html")
        if name.replace("_", "").isalnum() and page.is_file():
            self._send(200, page.read_text("utf-8"))
        else:
            self._send(404, "<title>Not found</title><p>Not found</p>")

    def do_POST(self) -> None:
        length = min(int(self.headers.get("Content-Length", 0)), 1_000_000)
        fields = parse_qs(self.rfile.read(length).decode("utf-8"))
        self.server.submissions.append({key: value[0] for key, value in fields.items()})
        self._send(200, "<title>Received</title><h1>Form received</h1>")

    def _send(self, status: int, html: str) -> None:
        body = html.encode("utf-8")
        try:
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except OSError:
            pass  # the browser stopped waiting

    def log_message(self, format: str, *args: object) -> None:
        pass


class LocalSite:
    """Serves the pages on this computer only."""

    def __init__(self) -> None:
        self._server = _Server()
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self._server.server_port}"

    @property
    def submissions(self) -> list[dict[str, str]]:
        """Every form that really reached the server."""
        return self._server.submissions

    def __enter__(self) -> LocalSite:
        self._thread.start()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self._server.shutdown()
        self._server.server_close()
