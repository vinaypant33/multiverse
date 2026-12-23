import sys
from pathlib import Path

import pytest

from multiverse.browser import finder
from multiverse.browser.finder import BrowserInfo, BrowserKind, FileIdentity
from multiverse.browser.launcher import build_arguments, is_directory_in_use, read_port_file
from multiverse.browser.session import check_url, is_browser_dialog
from multiverse.errors import BrowserNotFoundError, NavigationError


def test_impostor_is_skipped(tmp_path, monkeypatch):
    impostor, genuine = tmp_path / "a.exe", tmp_path / "b.exe"
    impostor.touch()
    genuine.touch()
    identities = {
        impostor: FileIdentity("BrowserOS", "BrowserOS neo", "1"),
        genuine: FileIdentity("Google LLC", "Google Chrome", "159"),
    }
    monkeypatch.setattr(finder, "candidate_paths", lambda kind: iter([impostor, genuine]))
    monkeypatch.setattr(finder, "read_file_identity", identities.get)
    assert finder.find_browser("chrome") == BrowserInfo(BrowserKind.CHROME, genuine, "159")


def test_missing_browser_is_reported(monkeypatch):
    monkeypatch.setattr(finder, "candidate_paths", lambda kind: iter([]))
    with pytest.raises(BrowserNotFoundError):
        finder.find_browser()


def test_identity_reader_rejects_other_programs():
    python = Path(sys.base_prefix) / "python.exe"
    assert finder.read_file_identity(python).company == "Python Software Foundation"
    assert finder.inspect_browser(python, BrowserKind.CHROME) is None
    assert finder.read_file_identity(Path(__file__)) is None


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        ("5123\n/devtools/browser/abc", (5123, "/devtools/browser/abc")),
        ("5123", None),
        ("", None),
        ("abc\n/devtools/browser/abc", None),
        ("99999\n/devtools/browser/abc", None),
        ("5123\n@evil.example/x", None),
    ],
)
def test_port_file(tmp_path, content, expected):
    (tmp_path / "DevToolsActivePort").write_text(content)
    assert read_port_file(tmp_path) == expected


def test_missing_files_are_handled(tmp_path):
    assert read_port_file(tmp_path) is None
    assert is_directory_in_use(tmp_path) is False


def test_arguments_never_widen_access(tmp_path):
    arguments = build_arguments(
        BrowserInfo(BrowserKind.CHROME, Path("chrome.exe"), "1"), tmp_path, headless=False
    )
    assert "--remote-debugging-port=0" in arguments
    assert f"--user-data-dir={tmp_path}" in arguments
    text = " ".join(arguments)
    assert "--remote-debugging-address" not in text
    assert "--remote-allow-origins" not in text
    assert "--no-sandbox" not in text


@pytest.mark.parametrize("url", ["https://example.com", "http://127.0.0.1:8/x", "about:blank"])
def test_allowed_urls(url):
    assert check_url(url) == url


@pytest.mark.parametrize(
    "url", ["javascript:alert(1)", "file:///C:/x", "chrome://settings", "example.com", "http://["]
)
def test_refused_urls(url):
    with pytest.raises(NavigationError):
        check_url(url)


def test_browser_dialogs_are_not_tabs():
    assert is_browser_dialog("edge://sync-confirmation-dialog/")
    for url in ("edge://newtab/", "https://dialog.example/popup", "about:blank"):
        assert not is_browser_dialog(url)
