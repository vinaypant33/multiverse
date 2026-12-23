"""Start and stop a browser process with its own user data directory."""

from __future__ import annotations

import asyncio
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

from multiverse.browser.finder import BrowserInfo
from multiverse.errors import BrowserLaunchError, ProfileInUseError

_PORT_FILE = "DevToolsActivePort"


@dataclass(frozen=True)
class LaunchedBrowser:
    process: subprocess.Popen[bytes]
    port: int
    websocket_url: str
    user_data_dir: Path


def is_directory_in_use(user_data_dir: Path) -> bool:
    """True while a browser holds this directory, even one we did not start."""
    try:
        with (user_data_dir / "lockfile").open("r+b"):
            return False
    except FileNotFoundError:
        return False
    except PermissionError:
        return True


def read_port_file(user_data_dir: Path) -> tuple[int, str] | None:
    """Read the port and websocket path, or None if they are not ready."""
    try:
        lines = (user_data_dir / _PORT_FILE).read_text("utf-8").splitlines()
    except (FileNotFoundError, PermissionError):
        return None
    if len(lines) < 2 or not lines[0].isdigit() or not lines[1].startswith("/devtools/"):
        return None
    port = int(lines[0])
    return (port, lines[1]) if 0 < port < 65536 else None


def build_arguments(browser: BrowserInfo, user_data_dir: Path, headless: bool) -> list[str]:
    arguments = [
        str(browser.path),
        f"--user-data-dir={user_data_dir}",
        "--remote-debugging-port=0",
        "--no-first-run",
        "--no-default-browser-check",
        # Keep covered windows working, because several profiles run at once.
        "--disable-backgrounding-occluded-windows",
        "--disable-renderer-backgrounding",
    ]
    if headless:
        arguments.append("--headless=new")
    arguments.append("about:blank")
    return arguments


async def launch_browser(
    browser: BrowserInfo, user_data_dir: Path, *, headless: bool = False, timeout: float = 30.0
) -> LaunchedBrowser:
    """Start the browser and wait until its control port is ready."""
    user_data_dir = user_data_dir.resolve()
    user_data_dir.mkdir(parents=True, exist_ok=True)
    if is_directory_in_use(user_data_dir):
        raise ProfileInUseError(
            "A browser window is already using this profile. Close that window first."
        )
    (user_data_dir / _PORT_FILE).unlink(missing_ok=True)
    try:
        process = subprocess.Popen(
            build_arguments(browser, user_data_dir, headless),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError as error:
        raise BrowserLaunchError(f"Could not start {browser.path}: {error}") from error

    try:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            ready = read_port_file(user_data_dir)
            if ready:
                port, path = ready
                return LaunchedBrowser(
                    process, port, f"ws://127.0.0.1:{port}{path}", user_data_dir
                )
            if process.poll() is not None:
                raise BrowserLaunchError(
                    f"{browser.kind.value.title()} closed during startup "
                    f"(exit code {process.returncode})."
                )
            await asyncio.sleep(0.05)
        raise BrowserLaunchError(
            f"{browser.kind.value.title()} did not open its control port within {timeout:g} s."
        )
    except BaseException:
        kill_process_tree(process)
        raise


def kill_process_tree(process: subprocess.Popen[bytes]) -> None:
    """Force-stop a browser that we started, including its child processes."""
    if process.poll() is not None:
        return
    subprocess.run(
        ["taskkill", "/PID", str(process.pid), "/T", "/F"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    try:
        process.wait(5)
    except subprocess.TimeoutExpired:
        process.kill()


async def wait_for_exit(launched: LaunchedBrowser, timeout: float) -> bool:
    """Wait until the process has ended and released its directory."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if launched.process.poll() is not None and not is_directory_in_use(
            launched.user_data_dir
        ):
            return True
        await asyncio.sleep(0.05)
    return False
