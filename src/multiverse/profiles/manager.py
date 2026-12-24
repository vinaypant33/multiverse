"""Create, open, list, close and delete browser profiles."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import shutil
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from types import TracebackType

from multiverse.browser.finder import BrowserKind, find_browser
from multiverse.browser.launcher import is_directory_in_use
from multiverse.browser.session import BrowserSession
from multiverse.config import data_dir
from multiverse.errors import (
    ConfirmationRequiredError,
    InvalidProfileNameError,
    ProfileError,
    ProfileExistsError,
    ProfileInUseError,
    ProfileNotFoundError,
)
from multiverse.profiles.lock import ProfileLock

logger = logging.getLogger(__name__)

_NAME = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9 _-]{0,48}[A-Za-z0-9_-])?")
_RESERVED = {"con", "prn", "aux", "nul"} | {
    f"{device}{number}" for device in ("com", "lpt") for number in range(1, 10)
}
_DETAILS_FILE = "profile.json"
_BROWSER_DATA = "browser-data"
_RELEASE_SECONDS = 10.0


async def _retry(action: Callable[[], object]) -> None:
    """Repeat a file operation while Windows still holds files after a close."""
    deadline = time.monotonic() + _RELEASE_SECONDS
    while True:
        try:
            await asyncio.to_thread(action)
            return
        except PermissionError:
            if time.monotonic() >= deadline:
                raise
            await asyncio.sleep(0.1)


@dataclass(frozen=True)
class ProfileInfo:
    name: str
    browser: BrowserKind
    created_at: datetime
    is_open: bool


class OpenProfile:
    """A profile whose browser is running."""

    def __init__(self, name: str, session: BrowserSession, lock: ProfileLock) -> None:
        self.name = name
        self.session = session
        self._lock = lock
        self._watcher = asyncio.create_task(self._watch(), name=f"profile-{name}")

    @property
    def is_open(self) -> bool:
        return not self._watcher.done()

    async def close(self) -> None:
        try:
            await self.session.close()
        finally:
            # The connection is closed now, so the watcher finishes the cleanup.
            await asyncio.shield(self._watcher)

    async def wait_closed(self) -> None:
        """Wait until the profile is closed, by code or by the user."""
        await asyncio.shield(self._watcher)

    async def _watch(self) -> None:
        try:
            await self.session.connection.wait_closed()
            await self.session.close()
        except Exception:
            logger.exception("Closing the browser for a profile failed.")
        finally:
            self._lock.release()

    async def __aenter__(self) -> OpenProfile:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self.close()


class ProfileManager:
    """Keeps each profile in its own folder, never the user's normal profile."""

    def __init__(self, home: Path | None = None) -> None:
        home = (home or data_dir()).resolve()
        self._profiles = home / "profiles"
        self._locks = home / "locks"
        self._open: dict[str, OpenProfile] = {}

    def create(self, name: str, browser: BrowserKind | str = BrowserKind.CHROME) -> ProfileInfo:
        folder = self._folder(name)
        kind = BrowserKind(browser)
        self._profiles.mkdir(parents=True, exist_ok=True)
        try:
            folder.mkdir()
        except FileExistsError as error:
            raise ProfileExistsError(f"A profile named '{name}' already exists.") from error
        details = {
            "name": name,
            "browser": kind.value,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        try:
            (folder / _DETAILS_FILE).write_text(json.dumps(details, indent=2), "utf-8")
        except BaseException:
            shutil.rmtree(folder, ignore_errors=True)
            raise
        return self.get(name)

    def get(self, name: str) -> ProfileInfo:
        folder = self._folder(name)
        try:
            details = json.loads((folder / _DETAILS_FILE).read_text("utf-8"))
            return ProfileInfo(
                name=details["name"],
                browser=BrowserKind(details["browser"]),
                created_at=datetime.fromisoformat(details["created_at"]),
                is_open=self._is_in_use(name),
            )
        except FileNotFoundError as error:
            raise ProfileNotFoundError(f"There is no profile named '{name}'.") from error
        except (ValueError, KeyError, TypeError) as error:
            raise ProfileError(f"The details of profile '{name}' are damaged.") from error

    def list(self) -> list[ProfileInfo]:
        if not self._profiles.is_dir():
            return []
        found = []
        for folder in sorted(self._profiles.iterdir(), key=lambda path: path.name.lower()):
            if not (folder / _DETAILS_FILE).is_file():
                continue
            try:
                found.append(self.get(folder.name))
            except ProfileError as error:
                logger.warning("Skipped a profile folder: %s", error)
        return found

    async def open(
        self, name: str, *, headless: bool = False, timeout: float = 30.0
    ) -> OpenProfile:
        """Start the browser for a profile. Fails if the profile is already open."""
        folder = self._folder(name)
        lock = self._lock(name)
        lock.acquire()
        try:
            info = self.get(name)
            session = await BrowserSession.start(
                find_browser(info.browser),
                folder / _BROWSER_DATA,
                headless=headless,
                timeout=timeout,
            )
        except BaseException:
            lock.release()
            raise
        profile = OpenProfile(info.name, session, lock)
        self._open[name.lower()] = profile
        return profile

    def opened(self) -> tuple[OpenProfile, ...]:
        """The profiles that this manager opened and that are still open."""
        return tuple(profile for profile in self._open.values() if profile.is_open)

    async def close(self, name: str) -> None:
        """Close a profile opened by this manager. Closing twice is harmless."""
        self._folder(name)
        profile = self._open.get(name.lower())
        if profile is not None:
            await profile.close()
        elif self.get(name).is_open:
            raise ProfileInUseError(f"Profile '{name}' was opened by another program.")

    async def close_all(self) -> None:
        results = await asyncio.gather(
            *(profile.close() for profile in self._open.values()), return_exceptions=True
        )
        errors = [result for result in results if isinstance(result, Exception)]
        if errors:
            raise ExceptionGroup("Some profiles did not close cleanly.", errors)

    async def delete(self, name: str, *, confirm: bool = False) -> None:
        """Permanently delete a closed profile, including its saved logins."""
        folder = self._folder(name)
        self.get(name)
        if confirm is not True:
            raise ConfirmationRequiredError(
                f"Deleting '{name}' removes its logins permanently. Pass confirm=True."
            )
        lock = self._lock(name)
        lock.acquire()
        try:
            if is_directory_in_use(folder / _BROWSER_DATA):
                raise ProfileInUseError(f"Close the browser window for '{name}' first.")
            # Renaming first means a half-finished deletion never looks usable.
            doomed = self._profiles / f".deleting-{uuid.uuid4().hex}"
            try:
                await _retry(lambda: folder.rename(doomed))
            except OSError as error:
                raise ProfileError(
                    f"Profile '{name}' was not deleted, because another program is using it."
                ) from error
            try:
                await _retry(lambda: shutil.rmtree(doomed))
            except OSError as error:
                raise ProfileError(
                    f"Some files of '{name}' could not be deleted. They are in {doomed}."
                ) from error
        finally:
            lock.release()
        self._open.pop(name.lower(), None)

    def _folder(self, name: str) -> Path:
        if not isinstance(name, str) or not _NAME.fullmatch(name) or name.lower() in _RESERVED:
            raise InvalidProfileNameError(
                "Use 1 to 50 letters, digits, spaces, hyphens or underscores, "
                "starting with a letter or digit."
            )
        folder = self._profiles / name
        if os.path.normcase(folder.resolve()) != os.path.normcase(folder):
            raise ProfileError(f"Profile '{name}' is a link to another folder.")
        return folder

    def _lock(self, name: str) -> ProfileLock:
        return ProfileLock(self._locks / f"{name.lower()}.lock")

    def _is_in_use(self, name: str) -> bool:
        if is_directory_in_use(self._profiles / name / _BROWSER_DATA):
            return True
        lock = self._lock(name)
        try:
            lock.acquire()
        except ProfileInUseError:
            return True
        lock.release()
        return False

    async def __aenter__(self) -> ProfileManager:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self.close_all()
