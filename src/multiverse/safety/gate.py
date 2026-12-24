"""Decides which actions need the user's approval.

This is ordinary code on purpose. A web page can mislead a language model, but
it cannot talk its way past these rules. When a rule is unsure, it asks.
"""

from __future__ import annotations

import asyncio
import re
import time
import unicodedata
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from multiverse.errors import ToolError

APPROVAL_SECONDS = 120.0

_ENGLISH = (
    r"send|submit|buy|purchase|order|check ?out|pay|payment|donate|delete|remove|erase|discard|"
    r"post|publish|share|reply|confirm|place|transfer|withdraw|book|reserve|subscribe|"
    r"unsubscribe|sign ?up|register|create account|apply|agree|accept|deactivate|"
    r"cancel (?:my )?(?:order|subscription|booking|account)|empty (?:trash|bin)|clear all"
)
_HINGLISH = r"bhej\w*|kharid\w*|khareed\w*|hata(?:o|en|ye|yen|na|do)?|mita\w*|bhugtan|jama"
_RISKY = re.compile(rf"\b(?:{_ENGLISH}|{_HINGLISH})\b", re.IGNORECASE)
_RISKY_HINDI = re.compile(
    "भेज|खरीद|हटा|मिटा|भुगतान|जमा|ऑर्डर|आर्डर|पुष्टि|सबमिट|डिलीट|प्रकाशित|पोस्ट|शेयर|बुक कर|सदस्यता"
)
_AGREES = re.compile(r"^\W*(?:yes|ok|okay|proceed|continue|haan?|ji haan?|हाँ|हां|ठीक)(?!\w)", re.I)
_CHOICES = {"checkbox", "radio", "dropdown", "textbox", "switch", "option"}


@dataclass(frozen=True)
class ApprovalRequest:
    """What the user is asked. Text from the page is shown, never obeyed."""

    action: str
    target: str
    reason: str
    page_url: str
    details: tuple[str, ...] = ()


Approver = Callable[[ApprovalRequest], Awaitable[bool]]


def _normal(text: str) -> str:
    return unicodedata.normalize("NFKD", text).replace("\u093c", "")


def is_risky_text(text: str, *, only_start: bool = False) -> bool:
    text = _normal(text).strip()
    for pattern in (_RISKY, _RISKY_HINDI):
        found = pattern.search(text)
        if found and (not only_start or found.start() == 0):
            return True
    return False


def reason_to_ask_before_click(element: dict[str, Any]) -> str | None:
    """Why this click needs approval, or None if it is harmless."""
    name = element["name"]
    if element["role"] in _CHOICES:
        return None
    form = element["form"]
    if element["submits"]:
        return None if form and form["search"] else "It submits a form."
    if element["navigates"]:
        # "Delete" as a link matters; "How to send a parcel" does not.
        return "It may change or send something." if is_risky_text(name, only_start=True) else None
    if is_risky_text(name):
        return "It may send, submit, buy or delete something."
    if element["in_dialog"] and _AGREES.match(_normal(name)):
        return "It confirms a question from the page."
    if not name:
        return "The button has no name, so its purpose is unclear."
    return None


def reason_to_ask_before_key(key: str, element: dict[str, Any] | None) -> str | None:
    """Why this key press needs approval. element is None if nothing is focused."""
    if key in ("Backspace", "Delete"):
        editing = element is not None and element["editable"]
        return None if editing else "It may delete something, because no text field is active."
    if key not in ("Enter", "Space") or element is None:
        return None
    if element["editable"]:
        if key == "Space":
            return None
        searching = element["form"]["search"] if element["form"] else element["search"]
        return None if searching else "Enter may send or submit this."
    return reason_to_ask_before_click(element)


class SafetyGate:
    """Asks the user. No answer, an error or no approver all mean no."""

    def __init__(self, approver: Approver | None = None) -> None:
        self._approver = approver
        self.waited = 0.0  # seconds spent waiting for the user

    async def ask(self, request: ApprovalRequest) -> bool:
        if self._approver is None:
            return False
        started = time.monotonic()
        try:
            async with asyncio.timeout(APPROVAL_SECONDS):
                return await self._approver(request) is True
        except TimeoutError:
            return False
        finally:
            self.waited += time.monotonic() - started

    async def require(self, request: ApprovalRequest) -> None:
        if self._approver is None:
            raise ToolError("needs_approval", f"This needs the user's approval. {request.reason}")
        if not await self.ask(request):
            raise ToolError("not_approved", "The user did not approve this action.")
