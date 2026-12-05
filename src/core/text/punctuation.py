"""Punctuation fixes: the dash rules, the space after a comma and the ellipsis character."""
import re

from core.text.dashes import dash_edits
from core.text.rich_edit import Edit, EditFinder

_COMMA_BEFORE_LETTER = re.compile(r",(?=[^\W\d_])")
_THREE_DOTS = re.compile(r"\.{3,}")
ELLIPSIS = "…"
_OPENING_AFTER = "([{«„“–—"
# key: (label, opening and closing quote; None takes „ ” for Latin text and « » for Cyrillic)
QUOTE_STYLES = {
    "auto": ("По письму: „…” в латинице, «…» в кириллице", None),
    "guillemets": ("Ёлочки «…»", ("«", "»")),
    "low": ("Румынские „…”", ("„", "”")),
    "curly": ("Английские “…”", ("“", "”")),
}


def comma_edits(text: str) -> list[Edit]:
    """Edits that put a space between a comma and the letter right after it."""
    return [(match.start(), match.end(), ", ") for match in _COMMA_BEFORE_LETTER.finditer(text)]


def typographic_quote(before: str, style: str, cyrillic: bool) -> str:
    """Return the quote of a style for a typed straight one: opening at the start of a line and after a space, a dash or a bracket, else closing.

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
    steps = [step for step, wanted in ((dash_edits, dashes), (comma_edits, commas), (ellipsis_edits, ellipsis)) if wanted]

    def find_edits(text: str) -> list[Edit]:
        edits: list[Edit] = []
        for step in steps:
            edits.extend(
                edit for edit in step(text)
                if not any(edit[0] < other_end and other_start < edit[1] for other_start, other_end, _ in edits)
            )
        return sorted(edits)

    return find_edits


punctuation_edits = punctuation_finder()
