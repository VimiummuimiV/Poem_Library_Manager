"""Which parts of a text a change replaced: found by line, then by word inside the lines that differ."""

import re
from difflib import SequenceMatcher
from typing import NamedTuple

_TOKEN = re.compile(r"\w+|\s+|[^\w\s]")
_MINIMUM_SIMILARITY = 0.5  # below it the words (or the lines) are other ones, and the whole change is what differs
_MAXIMUM_PAIRINGS = 400  # lines of a replaced block that are compared with each other, at most


class Change(NamedTuple):
    """A part of the old text and the part of the new text that took its place; an empty part has no length."""

    old_start: int
    old_end: int
    new_start: int
    new_end: int
    line_kind: str = ""  # removed or added for a line taken out or put in with its line break; else empty

    @property
    def whole_line(self) -> bool:
        """True for a line taken out or put in, not for a part of a line."""
        return bool(self.line_kind)

    @property
    def kind(self) -> str:
        """added when the old text has nothing in this place, removed when the new one has nothing, else changed."""
        if self.line_kind:  # an empty line has no length to tell it by
            return self.line_kind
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


def _line_similarity(old: str, new: str) -> float:
    """How much two lines resemble each other; 0 when they are other lines."""
    ratio = SequenceMatcher(None, old, new, autojunk=False).ratio()
    return ratio if ratio >= _MINIMUM_SIMILARITY else 0.0


def _aligned_lines(old_block: list[str], new_block: list[str]) -> list[tuple[int | None, int | None]]:
    """Pair the lines of a replaced block by resemblance, in their order; a line with no partner is paired with None.

    A big block is paired by position: looking for the best partners takes too long.
    Lines with no partner on either side stand in the order of the stanzas: lines put in come first when they go on
    with the lines before them, and the lines taken out start with an empty line, as a stanza does.
    """
    old_count, new_count = len(old_block), len(new_block)
    if old_count * new_count > _MAXIMUM_PAIRINGS:
        paired = min(old_count, new_count)
        return (
            [(offset, offset) for offset in range(paired)]
            + [(offset, None) for offset in range(paired, old_count)]
            + [(None, offset) for offset in range(paired, new_count)]
        )
    similarity = [[_line_similarity(old, new) for new in new_block] for old in old_block]
    best = [[0.0] * (new_count + 1) for _ in range(old_count + 1)]  # the best total of the lines from here on
    for old_line in range(old_count - 1, -1, -1):
        for new_line in range(new_count - 1, -1, -1):
            score = similarity[old_line][new_line]
            together = best[old_line + 1][new_line + 1] + score if score else 0.0
            best[old_line][new_line] = max(together, best[old_line + 1][new_line], best[old_line][new_line + 1])
    pairs, old_line, new_line = [], 0, 0
    while old_line < old_count or new_line < new_count:
        if old_line == old_count:
            pairs.append((None, new_line))
            new_line += 1
        elif new_line == new_count:
            pairs.append((old_line, None))
            old_line += 1
        elif similarity[old_line][new_line] and best[old_line][new_line] == (
            best[old_line + 1][new_line + 1] + similarity[old_line][new_line]
        ):
            pairs.append((old_line, new_line))
            old_line, new_line = old_line + 1, new_line + 1
        elif best[old_line][new_line] == best[old_line + 1][new_line]:
            pairs.append((old_line, None))
            old_line += 1
        else:
            pairs.append((None, new_line))
            new_line += 1
    return _ordered_alone(pairs, old_block, new_block)


def _ordered_alone(
    pairs: list[tuple[int | None, int | None]], old_block: list[str], new_block: list[str]
) -> list[tuple[int | None, int | None]]:
    """Put the lines with no partner between two pairs in order: those taken out first, except that lines put in come
    first when the lines taken out begin a new stanza and they do not, for they go on with the stanza before.
    """
    ordered, taken_out, put_in = [], [], []

    def flush() -> None:
        starts_stanza = bool(taken_out) and not old_block[taken_out[0][0]]
        goes_on = bool(put_in) and bool(new_block[put_in[0][1]])
        ordered.extend(put_in + taken_out if starts_stanza and goes_on else taken_out + put_in)
        taken_out.clear()
        put_in.clear()

    for pair in pairs:
        if pair[1] is None:
            taken_out.append(pair)
        elif pair[0] is None:
            put_in.append(pair)
        else:
            flush()
            ordered.append(pair)
    flush()
    return ordered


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
        old_done = new_done = 0  # the lines of the block passed so far
        for old_offset, new_offset in _aligned_lines(old_lines[old_first:old_last], new_lines[new_first:new_last]):
            if old_offset is not None and new_offset is not None:
                old_line, new_line = old_first + old_offset, new_first + new_offset
                found += _changes_in_line(
                    old_lines[old_line], old_starts[old_line], new_lines[new_line], new_starts[new_line]
                )
            elif new_offset is None:  # a line the other text has no partner for is a change as a whole
                line, place = old_first + old_offset, new_starts[new_first + new_done]
                found.append(Change(old_starts[line], old_starts[line] + len(old_lines[line]), place, place, "removed"))
            else:
                line, place = new_first + new_offset, old_starts[old_first + old_done]
                found.append(Change(place, place, new_starts[line], new_starts[line] + len(new_lines[line]), "added"))
            old_done += old_offset is not None
            new_done += new_offset is not None
    return found
