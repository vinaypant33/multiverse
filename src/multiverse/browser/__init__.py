"""Finding, starting and talking to the browser."""

from multiverse.browser.cdp import CdpConnection
from multiverse.browser.finder import BrowserInfo, BrowserKind, find_browser
from multiverse.browser.session import BrowserSession, Tab, TabInfo

__all__ = [
    "BrowserInfo",
    "BrowserKind",
    "BrowserSession",
    "CdpConnection",
    "Tab",
    "TabInfo",
    "find_browser",
]
