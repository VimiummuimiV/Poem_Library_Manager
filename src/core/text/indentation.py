"""Moving whole lines one tab to the right or back."""

from core.text.rich_edit import Edit

TAB = "\t"
_SPACES_PER_TAB = 4  # an indent made of spaces goes back by as many as one tab stands for


def _line_starts(text: str, first: int, last: int) -> list[int]:
    """Return where the lines of a selection (or of the cursor, when first equals last) start."""
    if last > first and text[last - 1] == "\n":
        last -= 1  # the selection ends where the next line begins: that line holds nothing selected
    starts = [text.rfind("\n", 0, first) + 1]
    starts += [position + 1 for position in range(first, last) if text[position] == "\n"]
    return starts


def indent_edits(text: str, first: int, last: int) -> list[Edit]:
    """Edits that put a tab before every selected line; empty lines among several stay empty."""
    starts = _line_starts(text, first, last)
    return [(start, start, TAB) for start in starts if len(starts) == 1 or text[start : start + 1] not in ("", "\n")]


def outdent_edits(text: str, first: int, last: int) -> list[Edit]:
    """Edits that take one tab, or the spaces standing for it, from the start of every selected line."""
    edits = []
    for start in _line_starts(text, first, last):
        indent = text[start : start + _SPACES_PER_TAB]
        length = 1 if indent.startswith(TAB) else len(indent) - len(indent.lstrip(" "))
        if length:
            edits.append((start, start + length, ""))
    return edits
