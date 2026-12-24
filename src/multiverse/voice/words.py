"""Words with a fixed meaning. No language model is involved here.

A stop must work at once, and only a clear yes may allow a risky action.
"""

from __future__ import annotations

import difflib
import re
import unicodedata
from typing import Literal

Control = Literal["stop", "pause", "continue", "back", "repeat"]

_CONTROL: dict[Control, tuple[str, ...]] = {
    "stop": (
        "stop", "stop it", "stop now", "stop stop", "halt", "cancel", "abort", "ruko", "ruk jao",
        "ruk ja", "ruko ruko", "rukiye", "bas", "bas karo", "band karo", "rehne do",
        "रुको", "रुक जाओ", "रुक जा", "रुको रुको", "रुकिए", "रुकिये", "रोको", "बस", "बस करो",
        "बंद करो", "रहने दो", "स्टॉप", "स्टाप", "कैंसल",
    ),
    "pause": (
        "pause", "wait", "hold on", "one moment", "ek minute", "thoda ruko", "thehro",
        "एक मिनट", "थोड़ा रुको", "ठहरो", "पॉज", "पॉज़", "पौज", "पूज",
    ),
    "continue": (
        "continue", "go on", "resume", "carry on", "keep going", "aage badho", "chalu rakho",
        "jaari rakho", "आगे बढ़ो", "जारी रखो", "चालू रखो", "कंटिन्यू", "कन्टिन्यू",
    ),
    "back": (
        "go back", "back", "previous page", "wapas jao", "peeche jao", "piche jao",
        "वापस जाओ", "पीछे जाओ", "गो बैक", "वापस चलो",
    ),
    "repeat": (
        "repeat", "repeat that", "say that again", "say again", "phir se bolo", "dobara bolo",
        "फिर से बोलो", "दोबारा बोलो", "दुबारा बोलो", "रिपीट", "फिर से बताओ",
    ),
}
_YES = (
    "yes", "yes please", "yes do it", "yes go ahead", "go ahead", "haan", "han", "haa", "ji haan",
    "haan ji", "haan kar do", "haan karo", "haan bhej do", "kar do", "bilkul",
    "हाँ", "हां", "जी हाँ", "जी हां", "हाँ जी", "हां जी", "हाँ कर दो", "हां कर दो", "हाँ करो",
    "हां करो", "हाँ भेज दो", "हां भेज दो", "कर दो", "बिल्कुल", "बिलकुल", "यस",
)
_NO = (
    "no", "no thanks", "no no", "dont", "do not", "dont do it", "nahi", "nahin", "nahi nahi",
    "mat karo", "नहीं", "नहि", "नही", "नहीं नहीं", "मत करो", "ना", "नो", "जी नहीं",
)
_POLITE = {"please", "ok", "okay", "hey", "plz", "प्लीज", "प्लीज़", "अरे", "ओके", "now", "अभी", "जी"}
_SECRET = re.compile(
    r"(?:\b(?:password|passcode|pass ?word|pin|otp|cvv|card number)\b|पासवर्ड|ओटीपी|पिन|सीवीवी|"
    r"कार्ड नंबर)\W*(?:is|was|hai|=|:|है)?\W*\S*\d\S*"
    r"|(?:\b(?:password|passcode|pass ?word)\b|पासवर्ड)\s*(?:is|hai|=|:|है)\s*\S+",
    re.IGNORECASE,
)


def normal(text: str) -> str:
    """Lower case without punctuation, so that spelling details do not matter."""
    text = unicodedata.normalize("NFKC", text).casefold().replace("'", "").replace("’", "")
    text = "".join(
        letter if unicodedata.category(letter)[0] in "LMN" else " " for letter in text
    )
    return " ".join(text.split())


def _key(text: str) -> str:
    """Also treat Hindi spellings alike that differ only in small marks."""
    text = unicodedata.normalize("NFD", normal(text))
    return text.replace("\u093c", "").replace("\u0901", "\u0902")


_CONTROL_KEYS = {_key(phrase): name for name, phrases in _CONTROL.items() for phrase in phrases}
_YES_KEYS, _NO_KEYS = {_key(phrase) for phrase in _YES}, {_key(phrase) for phrase in _NO}
_POLITE_KEYS = {_key(word) for word in _POLITE}


def _plain(text: str) -> str:
    words = _key(text).split()
    kept = [word for word in words if word not in _POLITE_KEYS]
    return " ".join(kept or words)


def control_word(text: str) -> Control | None:
    """The command, but only if nothing else was said."""
    sentences = [part for part in re.split(r"[.!?।]+", text) if part.strip()]
    if len(sentences) == 2:
        # Speech recognition sometimes writes one command in both alphabets.
        first, second = map(_control_word, sentences)
        if is_hindi(sentences[0]) != is_hindi(sentences[1]) and (first or second):
            return first or second
    return _control_word(text)


def _control_word(text: str) -> Control | None:
    found = _CONTROL_KEYS.get(_key(text)) or _CONTROL_KEYS.get(_plain(text))
    if found:
        return found
    # "stop stop stop" and "ruko ruko ruko" when someone is in a hurry
    words = set(_plain(text).split())
    if len(words) == 1 and (found := _CONTROL_KEYS.get(next(iter(words)))):
        return found
    return _nearly(text)


def _nearly(text: str) -> Control | None:
    """Accept small mistakes of the speech recognition in short Hindi commands.

    An unwanted stop or pause does no harm. A yes is never guessed like this.
    """
    heard = _plain(text).replace(" ", "")
    if not is_hindi(heard) or len(_plain(text).split()) > 3 or len(heard) < 4:
        return None
    if _plain(text) in _YES_KEYS or _plain(text) in _NO_KEYS:
        return None
    closest = max(
        _CONTROL_KEYS,
        key=lambda phrase: _likeness(heard, phrase.replace(" ", "")),
    )
    return _CONTROL_KEYS[closest] if _likeness(heard, closest.replace(" ", "")) > 0.8 else None


# Sounds that speech recognition confuses most often count as the same.
_SAME_SOUND = str.maketrans(
    {
        letter: group[0]
        for group in ("कखगघ", "चछजझ", "टठडढतथदध", "पफबभव", "शषस", "नणङञ")
        for letter in group
    }
)


def _likeness(first: str, second: str) -> float:
    """Consonants count twice, because Hindi vowel signs are misheard most often."""
    whole = difflib.SequenceMatcher(None, first, second, autojunk=False).ratio()
    bones = [
        "".join(letter for letter in word if unicodedata.category(letter)[0] == "L").translate(
            _SAME_SOUND
        )
        for word in (first, second)
    ]
    return (whole + 2 * difflib.SequenceMatcher(None, *bones, autojunk=False).ratio()) / 3


def yes_or_no(text: str) -> bool | None:
    """True or False only for a clear answer, otherwise None."""
    plain = _plain(text)
    if plain in _NO_KEYS or _key(text) in _NO_KEYS:
        return False
    if plain in _YES_KEYS or _key(text) in _YES_KEYS:
        return True
    words = set(plain.split())
    if len(words) == 1:
        word = words.pop()
        return True if word in _YES_KEYS else False if word in _NO_KEYS else None
    return None


def contains_secret(text: str) -> bool:
    """Whether someone is saying a password or code out loud."""
    return bool(_SECRET.search(text))


def is_echo(heard: str, spoken: str) -> bool:
    """Whether the microphone only picked up the app's own voice."""
    words, own = normal(heard).split(), set(normal(spoken).split())
    return bool(words) and sum(word in own for word in words) >= 0.7 * len(words)


def is_hindi(text: str) -> bool:
    return any("\u0900" <= letter <= "\u097f" for letter in text)
