"""Plain find and replace."""

import re
from functools import partial

from core.text.rich_edit import Edit, EditFinder


def find_matches(text: str, query: str, match_case: bool, whole_word: bool) -> list[tuple[int, int]]:
    """Return the spans of every occurrence of query."""
    if not query:
        return []
    pattern = re.escape(query)
    if whole_word:
        pattern = rf"(?<!\w){pattern}(?!\w)"
    flags = 0 if match_case else re.IGNORECASE
    return [match.span() for match in re.finditer(pattern, text, flags)]


def _keep_case(found: str, replacement: str, match_case: bool) -> str:
    if not match_case and found[:1].isupper() and replacement[:1].islower():
        return replacement[0].upper() + replacement[1:]
    return replacement


def _replace_edits(query: str, replacement: str, match_case: bool, whole_word: bool, text: str) -> list[Edit]:
    return [
        (start, end, _keep_case(text[start:end], replacement, match_case))
        for start, end in find_matches(text, query, match_case, whole_word)
    ]


def replace_finder(query: str, replacement: str, match_case: bool, whole_word: bool) -> EditFinder:
    """Return a finder that replaces every occurrence; a capitalised word stays capitalised."""
    return partial(_replace_edits, query, replacement, match_case, whole_word)
