"""Punctuation fixes: the dash rules, the space after a mark and the ellipsis character."""

import re

from core.text.cleanup import CLOSING, OPENING, OPENING_QUOTES
from core.text.dashes import dash_edits
from core.text.rich_edit import Edit, EditFinder

_SPACED_MARKS = ",;:!?.…"  # the marks that must be followed by a space before a word
_MARK_BEFORE_TEXT = re.compile(rf"[{re.escape(_SPACED_MARKS)}](?=[^\W\d_]|[{OPENING_QUOTES}])")
_THREE_DOTS = re.compile(r"\.{3,}")
ELLIPSIS = "…"
_OPENING_AFTER = OPENING + "“–—"
_CLOSERS = CLOSING + "\"’"  # a sentence may end with them before its full stop
# key: (label, opening and closing quote; None takes „ ” for Latin text and « » for Cyrillic)
QUOTE_STYLES = {
    "auto": ("По письму: „…” в латинице, «…» в кириллице", None),
    "guillemets": ("Ёлочки «…»", ("«", "»")),
    "low": ("Румынские „…”", ("„", "”")),
    "curly": ("Английские “…”", ("“", "”")),
}


def _space_needed(text: str, index: int) -> bool:
    """True when the mark at index sits against the letter or opening quote after it and needs a space.

    A comma, semicolon, question and exclamation mark always do. The rest are not sure: an ellipsis and a colon
    must have text before them (a line may begin with an ellipsis; a colon after a letter, not in 12:30), and a full
    stop only before a capital after a small letter, a digit, a closer or the other dots of an ellipsis that is still
    three dots, so that т.е., А.С. and site.ro stay whole.
    """
    mark, following = text[index], text[index + 1]
    previous = text[index - 1] if index else ""
    if mark == "," and previous == "," and not (index > 1 and (text[index - 2].isalnum() or text[index - 2] == ",")):
        return False  # two commas at the start of a word are a low quote typed by mistake; the cleanup fixes them
    if following in OPENING_QUOTES:
        return bool(previous) and not previous.isspace() and previous not in _OPENING_AFTER
    if mark in ",;!?":
        return True
    if mark == "…":
        return bool(previous) and not previous.isspace() and previous not in _OPENING_AFTER
    if mark == ":":
        return previous.isalpha()
    ends_ellipsis = text[max(index - 2, 0) : index] == ".."
    return following.isupper() and (previous.islower() or previous.isdigit() or previous in _CLOSERS or ends_ellipsis)


def mark_space_edits(text: str) -> list[Edit]:
    """Edits that put a space between a punctuation mark and the letter or opening quote glued to it."""
    return [
        (match.end(), match.end(), " ")  # an insertion, so that the ellipsis fix may still turn the dots into …
        for match in _MARK_BEFORE_TEXT.finditer(text)
        if _space_needed(text, match.start())
    ]


def space_needed_after_typing(before: str, typed: str) -> bool:
    """True when a typed letter, right after the text before the cursor, needs a space between it and a mark."""
    return bool(before) and before[-1] in _SPACED_MARKS and _space_needed(before + typed, len(before) - 1)


def typographic_quote(before: str, style: str, cyrillic: bool) -> str:
    """Return the quote of a style for a typed straight one: opening at the start of a line and after a space, a dash
    or a bracket, else closing.

    The automatic style takes „…” for Latin text and «…» for Cyrillic text; an unknown style is the automatic one.
    """
    pair = QUOTE_STYLES.get(style, QUOTE_STYLES["auto"])[1] or (("«", "»") if cyrillic else ("„", "”"))
    opening = not before or before[-1].isspace() or before[-1] in _OPENING_AFTER
    return pair[0] if opening else pair[1]


def ellipsis_edits(text: str) -> list[Edit]:
    """Edits that turn three or more dots into the ellipsis character."""
    return [(match.start(), match.end(), ELLIPSIS) for match in _THREE_DOTS.finditer(text)]


def punctuation_finder(dashes: bool = True, commas: bool = True, ellipsis: bool = True) -> EditFinder:
    """Return a finder of the chosen fixes; an earlier fix wins where two of them touch the same text."""
    wanted_steps = ((dash_edits, dashes), (mark_space_edits, commas), (ellipsis_edits, ellipsis))
    steps = [step for step, wanted in wanted_steps if wanted]

    def find_edits(text: str) -> list[Edit]:
        edits: list[Edit] = []
        for step in steps:
            edits.extend(
                edit
                for edit in step(text)
                if not any(edit[0] < other_end and other_start < edit[1] for other_start, other_end, _ in edits)
            )
        return sorted(edits)

    return find_edits
