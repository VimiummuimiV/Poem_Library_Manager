"""Where Word breaks a flow of paragraphs into pages."""

from dataclasses import dataclass

_TOLERANCE = 0.01  # points, against rounding
_LINES_TOGETHER = 2  # widow control leaves no single line of a paragraph on a page
_TWIPS_PER_POINT = 20
_ROUNDING = 0.01  # of a twip


@dataclass(frozen=True)
class Block:
    """The measured lines of one paragraph and the rules that keep it on a page; all lengths in points."""

    # per line: the height of the glyphs and the distance to the next line (the line spacing included)
    lines: tuple[tuple[float, float], ...]
    space_before: float = 0.0
    space_after: float = 0.0
    keep_together: bool = False
    keep_next: bool = False
    widow_control: bool = False
    break_before: bool = False


@dataclass(frozen=True)
class _Piece:
    """Lines of a block that stand on one page, the first of them at `top` below the upper margin."""

    block: int
    start: int
    end: int
    top: float


def line_advance(rule: str, line: float, natural: float) -> float:
    """The distance to the next line by the line spacing of Word; `line` counts lines for "auto", else points."""
    if rule == "exact":
        return line
    if rule == "atLeast":
        return max(natural, line)
    # whole twips, cut off: else the rounding of a page of lines moves its last one to the next page
    return int(natural * line * _TWIPS_PER_POINT + _ROUNDING) / _TWIPS_PER_POINT


def _gap(previous: Block | None, block: Block) -> float:
    """Word takes the larger of the two spaces between paragraphs, not their sum."""
    if previous is None:
        return block.space_before
    return max(previous.space_after, block.space_before)


def _kept_height(blocks: list[Block], first: int) -> float:
    """Height that must fit on the page of the block: it and all that keeps with the next one."""
    height = 0.0
    index = first
    while True:
        block = blocks[index]
        if index > first:
            height += _gap(blocks[index - 1], block)
        chained = block.keep_next and index + 1 < len(blocks) and not blocks[index + 1].break_before
        if chained:
            height += sum(advance for _, advance in block.lines)
            index += 1
            continue
        count = len(block.lines)
        if not block.keep_together and index > first:
            count = min(count, _LINES_TOGETHER if block.widow_control else 1)
        return height + sum(advance for _, advance in block.lines[:count - 1]) + block.lines[count - 1][0]


def _fitting_lines(block: Block, start: int, space: float) -> int:
    count = 0
    used = 0.0
    for natural, advance in block.lines[start:]:
        if used + natural > space + _TOLERANCE:
            break
        used += advance
        count += 1
    return count


def paginate(blocks: list[Block], page_height: float, moved: list[int] | None = None) -> list[list[_Piece]]:
    """Place the blocks on pages of the given height between the margins.

    `moved` collects the blocks that start a page only because the blocks kept with them did not fit: some of
    their lines would have stayed on the page before.
    """
    pages: list[list[_Piece]] = [[]]
    bottom = 0.0  # of the last line on the page
    previous = None
    for index, block in enumerate(blocks):
        if block.break_before and previous is not None:
            pages.append([])
            top = block.space_before
        else:
            top = bottom + _gap(previous, block)
            chain_start = previous is None or not previous.keep_next
            if (
                pages[-1]
                and chain_start
                and (block.keep_together or block.keep_next)
                and top + _kept_height(blocks, index) > page_height + _TOLERANCE
            ):
                if moved is not None and _fitting_lines(block, 0, page_height - top) > 0:
                    moved.append(index)
                pages.append([])
                top = 0.0  # space before is dropped at the top of a page Word breaks by itself
        start = 0
        while start < len(block.lines):
            left = len(block.lines) - start
            count = _fitting_lines(block, start, page_height - top)
            if count < left and block.widow_control:
                if left - count < _LINES_TOGETHER:
                    count = left - _LINES_TOGETHER
                if count < _LINES_TOGETHER:
                    count = 0
            if count <= 0:
                if pages[-1]:
                    pages.append([])
                    top = 0.0
                    continue
                count = max(1, _fitting_lines(block, start, page_height - top))
            pages[-1].append(_Piece(index, start, start + count, top))
            top += sum(advance for _, advance in block.lines[start:start + count])
            start += count
            if start < len(block.lines):
                pages.append([])
                top = 0.0
        bottom = top
        previous = block
    return pages
