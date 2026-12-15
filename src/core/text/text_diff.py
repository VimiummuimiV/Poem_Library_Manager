"""Which parts of a text a change replaced: found by line, then by word inside the lines that differ."""

import re
from difflib import SequenceMatcher
from typing import NamedTuple

_TOKEN = re.compile(r"\w+|\s+|[^\w\s]")
_MINIMUM_SIMILARITY = 0.5  # below it the words are other words, and the whole change is what differs


class Change(NamedTuple):
    """A part of the old text and the part of the new text that took its place; an empty part has no length."""

    old_start: int
    old_end: int
    new_start: int
    new_end: int

    @property
    def kind(self) -> str:
        """added when the old text has nothing in this place, removed when the new one has nothing, else changed."""
        if self.old_start == self.old_end:
            return "added"
        return "removed" if self.new_start == self.new_end else "changed"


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


def characters_in(old: str, new: str, change: Change) -> list[Change]:
    """Return the characters that differ inside one change: a space, a quote or a letter of a word; the change itself
    when one of its sides is empty or the two sides hardly resemble each other.
    """
    old_part, new_part = old[change.old_start : change.old_end], new[change.new_start : change.new_end]
    matcher = SequenceMatcher(None, old_part, new_part, autojunk=False)
    if not old_part or not new_part or matcher.ratio() < _MINIMUM_SIMILARITY:
        return [change]
    return [
        Change(
            change.old_start + old_first,
            change.old_start + old_last,
            change.new_start + new_first,
            change.new_start + new_last,
        )
        for tag, old_first, old_last, new_first, new_last in matcher.get_opcodes()
        if tag != "equal"
    ]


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
