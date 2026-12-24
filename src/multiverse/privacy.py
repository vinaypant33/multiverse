"""Remove private details before anything is written to disk."""

from __future__ import annotations

import re

_SECRETS = (
    # what follows the word password, PIN, OTP and so on
    re.compile(
        r"((?:\b(?:passwords?|passcode|pin|otp|cvv|cvc)\b|पासवर्ड|ओटीपी|पिन)\W{0,3}"
        r"(?:(?:is|hai|है)\W+)?)(?=\S*\d|(?<=is )|(?<=hai )|(?<=है )|(?<=[:=] )|(?<=[:=]))\S+",
        re.IGNORECASE,
    ),
)
_CARD = re.compile(r"\b(?:\d[ -]?){12,18}\d\b")
_EMAIL = re.compile(r"[^\s@\"'<>,;:()]+@[^\s@\"'<>,;:()]+\.[^\s@\"'<>,;:()]+")
_PHONE = re.compile(r"(?<![\w.])\+?\d[\d ()-]{8,14}\d(?!\w)")


def hide_secrets(text: str) -> str:
    """For the history: passwords, codes and card numbers are never kept."""
    for pattern in _SECRETS:
        text = pattern.sub(r"\1[hidden]", text)
    return _CARD.sub("[card number]", text)


def hide_personal(text: str) -> str:
    """For learning data: also remove email addresses and phone numbers."""
    return _PHONE.sub("[phone]", _EMAIL.sub("[email]", hide_secrets(text)))
