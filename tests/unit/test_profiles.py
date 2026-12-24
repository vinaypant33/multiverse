import asyncio
import subprocess
import sys

import pytest

from multiverse.browser.finder import BrowserKind
from multiverse.errors import (
    ConfirmationRequiredError,
    InvalidProfileNameError,
    ProfileError,
    ProfileExistsError,
    ProfileInUseError,
    ProfileNotFoundError,
)
from multiverse.profiles import ProfileManager
from multiverse.profiles.lock import ProfileLock


@pytest.fixture
def manager(tmp_path):
    return ProfileManager(tmp_path)


async def test_create_list_and_delete(manager, tmp_path):
    manager.create("Work", "edge")
    manager.create("home")
    assert [(p.name, p.browser, p.is_open) for p in manager.list()] == [
        ("home", BrowserKind.CHROME, False),
        ("Work", BrowserKind.EDGE, False),
    ]
    await manager.delete("Work", confirm=True)
    assert [p.name for p in manager.list()] == ["home"]
    assert [p.name for p in (tmp_path / "profiles").iterdir()] == ["home"]


def test_duplicate_names_ignore_case(manager):
    manager.create("Work")
    with pytest.raises(ProfileExistsError):
        manager.create("work")


@pytest.mark.parametrize(
    "name",
    ["", " ", ".", "..", "../x", "a/b", "a\\b", "C:x", "a.", "a ", "CON", "lpt1", "x" * 51, "a\n"],
)
async def test_unsafe_names_are_refused(manager, name):
    for action in (manager.create, manager.get):
        with pytest.raises(InvalidProfileNameError):
            action(name)
    with pytest.raises(InvalidProfileNameError):
        await manager.delete(name, confirm=True)


async def test_delete_needs_confirmation(manager):
    manager.create("keep")
    with pytest.raises(ConfirmationRequiredError):
        await manager.delete("keep")
    assert manager.get("keep").name == "keep"


async def test_missing_profile(manager):
    with pytest.raises(ProfileNotFoundError):
        await manager.delete("nobody", confirm=True)
    with pytest.raises(ProfileNotFoundError):
        await manager.open("nobody")


def test_damaged_profile_does_not_hide_the_others(manager, tmp_path):
    manager.create("bad")
    manager.create("good")
    (tmp_path / "profiles" / "bad" / "profile.json").write_text("{")
    assert [p.name for p in manager.list()] == ["good"]


def test_lock_blocks_this_process_and_others(tmp_path):
    path = tmp_path / "p.lock"
    code = (
        "import sys; from pathlib import Path; "
        "from multiverse.profiles.lock import ProfileLock; "
        "ProfileLock(Path(sys.argv[1])).acquire()"
    )
    lock = ProfileLock(path)
    lock.acquire()
    with pytest.raises(ProfileInUseError):
        ProfileLock(path).acquire()
    other = subprocess.run([sys.executable, "-c", code, str(path)], capture_output=True, text=True)
    assert "ProfileInUseError" in other.stderr
    lock.release()
    assert subprocess.run([sys.executable, "-c", code, str(path)]).returncode == 0


async def test_locked_profile_cannot_be_opened_or_deleted(manager, tmp_path):
    manager.create("busy")
    lock = ProfileLock(tmp_path / "locks" / "busy.lock")
    lock.acquire()
    try:
        assert manager.get("busy").is_open
        with pytest.raises(ProfileInUseError):
            await manager.open("BUSY")
        with pytest.raises(ProfileInUseError):
            await manager.delete("busy", confirm=True)
    finally:
        lock.release()


async def test_linked_folder_is_refused_and_its_target_survives(manager, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep.txt").write_text("important")
    manager.create("normal")
    link = tmp_path / "profiles" / "linked"
    subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(outside)], check=True)
    with pytest.raises(ProfileError):
        await manager.delete("linked", confirm=True)
    assert (outside / "keep.txt").read_text() == "important"
    assert [p.name for p in manager.list()] == ["normal"]


async def test_delete_waits_for_files_to_be_released(manager, tmp_path):
    manager.create("held")
    held = (tmp_path / "profiles" / "held" / "profile.json").open()
    asyncio.get_running_loop().call_later(0.5, held.close)
    await manager.delete("held", confirm=True)
    assert list((tmp_path / "profiles").iterdir()) == []


async def test_delete_that_stays_blocked_keeps_the_profile(manager, tmp_path, monkeypatch):
    monkeypatch.setattr("multiverse.profiles.manager._RELEASE_SECONDS", 0.2)
    manager.create("held")
    with (tmp_path / "profiles" / "held" / "profile.json").open():
        with pytest.raises(ProfileError):
            await manager.delete("held", confirm=True)
    assert manager.get("held").name == "held"


async def test_open_creates_a_missing_profile_only_when_asked(manager, monkeypatch):
    class Started(Exception):
        pass

    async def start(*arguments, **options):
        raise Started

    monkeypatch.setattr("multiverse.profiles.manager.BrowserSession.start", start)
    monkeypatch.setattr("multiverse.profiles.manager.find_browser", lambda kind: kind)
    with pytest.raises(ProfileNotFoundError):
        await manager.open("new")
    assert manager.list() == []
    for _ in range(2):
        with pytest.raises(Started):
            await manager.open("new", create=True)
    assert [profile.name for profile in manager.list()] == ["new"]
