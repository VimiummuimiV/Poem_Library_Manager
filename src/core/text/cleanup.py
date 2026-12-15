"""Cleaning of spaces and stray characters; the indentation at the start of a line is never touched."""

import re

from core.text.diacritics import CEDILLA_TO_COMMA
from core.text.homoglyphs import homoglyph_edits
from core.text.rich_edit import Edit, EditFinder, apply_to_text

_OPENING_BRACKETS = "([{"
OPENING_QUOTES = "«„"
_CLOSING_BRACKETS = ")]}"
_CLOSING_QUOTES = "»”"
OPENING = _OPENING_BRACKETS + OPENING_QUOTES
CLOSING = _CLOSING_BRACKETS + _CLOSING_QUOTES
_MARKS = ",;:!?"
_DASHES = "-–—"
_NOT_SPACE = r"[^ \t\n\u2028]"


def _finder(pattern: str, replacement) -> EditFinder:
    """A finder that replaces every match; replacement is a text or a function of the matched text."""
    compiled = re.compile(pattern, re.MULTILINE)

    def find_edits(text: str) -> list[Edit]:
        return [
            (match.start(), match.end(), replacement(match.group()) if callable(replacement) else replacement)
            for match in compiled.finditer(text)
        ]

    return find_edits


# applied one after another: a later step relies on the earlier ones
CLEANUP_FINDERS: tuple[EditFinder, ...] = (
    # invisible characters: controls, soft hyphen, zero-width and direction marks, byte order mark
    _finder(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\xad\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u2069\ufeff]", ""),
    _finder(r"[\xa0\u2000-\u200a\u202f\u205f\u3000]", " "),  # no-break and typographic spaces
    _finder(r"[şţŞŢ]", lambda letter: letter.translate(CEDILLA_TO_COMMA)),  # Romanian takes a comma below
    _finder(r"(?<=[^\W\d_])[´`′‘](?=[^\W\d_])", "’"),  # stand-ins for the apostrophe
    _finder(rf"(?<={_NOT_SPACE}) {{2,}}(?={_NOT_SPACE})", " "),
    _finder(r"(?<=[^ \t])[ \t]+(?=$|\u2028)", ""),
    _finder(r"(?<![\w,]),,(?=[^\W_])", "„"),  # two commas typed for the low opening quote
    _finder(rf"(?<=[{re.escape(OPENING)}]) +(?={_NOT_SPACE})", ""),
    _finder(
        rf"(?<=[^ \t\n\u2028{re.escape(OPENING + _DASHES)}]) +"
        # a closer loses the space only when no word follows: a ” typed by mistake may open one
        rf"(?=[{re.escape(_MARKS)}]|[.…{re.escape(CLOSING)}](?!\w))",
        "",
    ),
    _finder(r"(?<=,),+(?!\w)|(?<=;);+", ""),
)


def tidy(text: str, *, mixed_letters: bool, spaces: bool) -> str:
    """Return the text with look-alike letters and/or spaces and stray characters put right."""
    finders = ((homoglyph_edits,) if mixed_letters else ()) + (CLEANUP_FINDERS if spaces else ())
    for find_edits in finders:
        text = apply_to_text(text, find_edits)
    return text


def is_surplus_space(before: str, typed: str) -> bool:
    """True for a typed space that would double a space between words or follow an opening bracket."""
    return typed == " " and bool(before.strip()) and (before.endswith(" ") or before[-1] in OPENING)


def spaces_before_mark(before: str, typed: str) -> int:
    """How many spaces to delete when a punctuation mark or a closing bracket is typed after them."""
    kept = before.rstrip(" ")
    if not typed or typed not in _MARKS + _CLOSING_BRACKETS or not kept.strip() or kept[-1] in OPENING + _DASHES:
        return 0
    return len(before) - len(kept)
