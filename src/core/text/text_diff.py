"""Which parts of a text a change replaced: found by line, then by word inside the lines that differ."""

import re
from difflib import SequenceMatcher
from typing import NamedTuple

_TOKEN = re.compile(r"\w+|\s+|[^\w\s]")


class Change(NamedTuple):
    """A part of the old text and the part of the new text that took its place; an empty part has no length."""

    old_start: int
    old_end: int
    new_start: int
    new_end: int


def _line_starts(lines: list[str]) -> list[int]:
    """Return the offset of every line, and of the end of the text after the last one."""
    starts = [0]
    for line in lines:
        starts.append(starts[-1] + len(line) + 1)
    return starts


def _changes_in_line(old: str, old_base: int, new: str, new_base: int) -> list[Change]:
    old_spans = [match.span() for match in _TOKEN.finditer(old)]
    new_spans = [match.span() for match in _TOKEN.finditer(new)]
    matcher = SequenceMatcher(
        None, [old[start:end] for start, end in old_spans], [new[start:end] for start, end in new_spans], autojunk=False
    )
    found = []
    for tag, old_first, old_last, new_first, new_last in matcher.get_opcodes():
        if tag != "equal":
            old_start = old_spans[old_first][0] if old_first < len(old_spans) else len(old)
            new_start = new_spans[new_first][0] if new_first < len(new_spans) else len(new)
            old_end = old_spans[old_last - 1][1] if old_last > old_first else old_start
            new_end = new_spans[new_last - 1][1] if new_last > new_first else new_start
            found.append(Change(old_base + old_start, old_base + old_end, new_base + new_start, new_base + new_end))
    return found


def changes_between(old: str, new: str) -> list[Change]:
    """Return the changes from the old text to the new one, in the order of the text."""
    old_lines, new_lines = old.split("\n"), new.split("\n")
    old_starts, new_starts = _line_starts(old_lines), _line_starts(new_lines)
    found = []
    for tag, old_first, old_last, new_first, new_last in SequenceMatcher(
        None, old_lines, new_lines, autojunk=False
    ).get_opcodes():
        if tag == "equal":
            continue
        paired = min(old_last - old_first, new_last - new_first)
        for offset in range(paired):
            old_line, new_line = old_first + offset, new_first + offset
            found += _changes_in_line(
                old_lines[old_line], old_starts[old_line], new_lines[new_line], new_starts[new_line]
            )
        # a line the other text has no partner for is a change as a whole
        for line in range(old_first + paired, old_last):
            found.append(
                Change(
                    old_starts[line],
                    old_starts[line] + len(old_lines[line]),
                    new_starts[new_first + paired],
                    new_starts[new_first + paired],
                )
            )
        for line in range(new_first + paired, new_last):
            found.append(
                Change(
                    old_starts[old_first + paired],
                    old_starts[old_first + paired],
                    new_starts[line],
                    new_starts[line] + len(new_lines[line]),
                )
            )
    return found
