"""Hyphens and dashes: a hyphen joins words, a long dash separates them and opens direct speech."""
import re

from core.text.rich_edit import Edit

HYPHEN = "-"
LONG_DASH = "—"
_DASHES = "-‐‑‒–—―−"
_DASH_GROUP = re.compile(rf"(?P<before>[ \t\u00a0]*)(?P<dash>[{_DASHES}]{{1,3}})(?P<after>[ \t\u00a0]*)")
_PUNCTUATION = ",.!?:;…»”\""


def _replacement(text: str, match: re.Match) -> str | None:
    before, dash, after = match.group("before", "dash", "after")
    previous = text[match.start() - 1] if match.start() else ""
    following = text[match.end()] if match.end() < len(text) else ""
    if not previous:
        return None if following.isdigit() and not after else f"{before}{LONG_DASH} " if following else None
    if not following:
        return f" {LONG_DASH}" if before or dash != HYPHEN else None
    if previous in _PUNCTUATION:
        return f" {LONG_DASH} "
    if before and after:
        return None if previous.isdigit() and following.isdigit() else f" {LONG_DASH} "
    if not before and not after:
        return HYPHEN if previous.isalpha() and following.isalpha() else None
    return f" {LONG_DASH} " if dash != HYPHEN else None


def dash_edits(text: str) -> list[Edit]:
    """Edits that put the right hyphen or dash everywhere in one line."""
    if not any(character.isalnum() for character in text):
        return []
    edits = []
    for match in _DASH_GROUP.finditer(text):
        replacement = _replacement(text, match)
        if replacement is not None and replacement != match.group():
            edits.append((match.start(), match.end(), replacement))
    return edits
