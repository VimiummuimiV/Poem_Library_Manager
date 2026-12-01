"""Punctuation fixes: the space after a comma, together with the dash rules."""
import re

from core.text.dashes import dash_edits
from core.text.rich_edit import Edit

_COMMA_BEFORE_LETTER = re.compile(r",(?=[^\W\d_])")


def comma_edits(text: str) -> list[Edit]:
    """Edits that put a space between a comma and the letter right after it."""
    return [(match.start(), match.end(), ", ") for match in _COMMA_BEFORE_LETTER.finditer(text)]


def punctuation_edits(text: str) -> list[Edit]:
    """The dash fixes and the missing spaces after commas."""
    edits = dash_edits(text)
    edits.extend(
        (start, end, replacement) for start, end, replacement in comma_edits(text)
        if not any(start < other_end and other_start < end for other_start, other_end, _ in edits)
    )
    return sorted(edits)
