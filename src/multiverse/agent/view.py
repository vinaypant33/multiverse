"""Describe the page to the model in as few words as possible."""

from __future__ import annotations

import difflib
import json
from typing import Any

FULL_TEXT = 1500  # read_page never returns more text than this


def estimate_tokens(text: str) -> int:
    """A cautious guess. Hindi needs far more tokens per letter than English."""
    plain = sum(character.isascii() for character in text)
    return plain // 3 + (len(text) - plain) + 1


def describe_element(element: dict[str, Any]) -> str:
    line = f'[{element["id"]}] {element["role"]} "{element["name"]}"'
    if element.get("private"):
        line += " (private, only the user may fill this in)"
    elif element.get("value"):
        line += f' = "{element["value"]}"'
    elif element["role"] in ("textbox", "searchbox"):
        line += " (empty)"
    notes = ["required"] if element.get("required") else []
    if element.get("options"):
        notes.append("options: " + " | ".join(element["options"]))
    if element.get("more_options"):
        notes.append(f"and {element['more_options']} more")
    if "checked" in element:
        notes.append("on" if element["checked"] else "off")
    if element.get("expanded"):
        notes.append("open")
    if element.get("disabled"):
        notes.append("disabled")
    return line + (f" ({', '.join(notes)})" if notes else "")


def describe_page(
    page: dict[str, Any],
    tabs: list[dict[str, Any]],
    whole_page: bool,
    limit: int,
    vision: bool = False,
) -> str:
    """The page in at most about limit tokens."""
    head = [f"Address: {page['url'][:200]}", f"Title: {page['title']}"]
    if len(tabs) > 1:
        head.append("Tabs:")
        head += [
            f"  tab {tab['tab_id']}: {tab['title'][:60]}{' (current)' if tab['current'] else ''}"
            for tab in tabs
        ]
    if not whole_page:
        head.append(
            "This is a long page. You only see the part on the screen: "
            f"{page['more_above']} elements are above and {page['more_below']} below. Use scroll."
        )
    text = page["page_text"]
    limit -= estimate_tokens("\n".join(head)) + 40
    while estimate_tokens(text) > limit // 2:
        text = text[: len(text) * 3 // 4]
    limit -= estimate_tokens(text)
    lines: list[str] = []
    left_out = page.get("not_listed", 0)
    for position, element in enumerate(page["elements"]):
        line = describe_element(element)
        limit -= estimate_tokens(line) + 1
        if limit < 0:
            left_out += len(page["elements"]) - position
            break
        lines.append(line)
    if left_out:
        lines.append(f"{left_out} more elements are not listed. Use find_element to find one.")
    nothing = "none"
    if vision:
        nothing = (
            "none with an ID. The page may be a drawing. "
            "Use click_by_description for anything that should be clicked."
        )
    return _harmless(
        "\n".join([*head, "Elements:", *(lines or [nothing]), "Text on the page:", text or "none"])
    )


def describe_change(before: dict[str, Any], after: dict[str, Any]) -> str:
    """What an action changed on the page, so that the model can check it."""
    if before["url"] != after["url"]:
        return f"Now on the page {json.dumps(after['title'], ensure_ascii=False)}."
    old, new = ([_without_id(item) for item in page["elements"]] for page in (before, after))
    parts = []
    for word, lines in (
        ("New", [line for line in new if line not in old]),
        ("Gone", [line for line in old if line not in new]),
    ):
        if lines:
            more = f" and {len(lines) - 4} more" if len(lines) > 4 else ""
            parts.append(f"{word}: {', '.join(lines[:4])}{more}.")
    text = _new_text(before["page_text"], after["page_text"])
    if text:
        parts.append(f"New text: {json.dumps(text, ensure_ascii=False)}.")
    return _harmless(" ".join(parts))[:500] or "The page looks the same as before."


def _without_id(element: dict[str, Any]) -> str:
    return describe_element(element).split("] ", 1)[1]


def _new_text(before: str, after: str) -> str:
    old, new = before.split(), after.split()
    matcher = difflib.SequenceMatcher(None, old, new, autojunk=False)
    added = [
        " ".join(new[start:end])
        for kind, _, _, start, end in matcher.get_opcodes()
        if kind in ("insert", "replace")
    ]
    return " … ".join(added)[:200]


def _harmless(text: str) -> str:
    """A page must not be able to end its own block in the prompt."""
    return text.replace("<page>", "(page)").replace("</page>", "(/page)")
