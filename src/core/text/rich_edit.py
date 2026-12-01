"""Replacing parts of a text while keeping the formatting around them."""
from collections.abc import Callable
from dataclasses import replace

from core.models import Line, PoemDocument, Run

Edit = tuple[int, int, str]
EditFinder = Callable[[str], list[Edit]]


def apply_to_text(text: str, find_edits: EditFinder) -> str:
    """Return the text with the edits of the finder applied."""
    for start, end, replacement in reversed(find_edits(text)):
        text = text[:start] + replacement + text[end:]
    return text


def _apply_to_line(line: Line, find_edits: EditFinder) -> Line:
    edits = find_edits(line.text)
    if not edits:
        return line
    characters = [(character, run.style) for run in line.runs for character in run.text]
    for start, end, replacement in reversed(edits):
        style = characters[min(start, len(characters) - 1)][1]
        characters[start:end] = [(character, style) for character in replacement]
    runs: list[Run] = []
    for character, style in characters:
        if runs and runs[-1].style == style:
            runs[-1] = Run(runs[-1].text + character, style)
        else:
            runs.append(Run(character, style))
    return Line(tuple(runs), line.alignment)


def apply_to_poem(poem: PoemDocument, find_edits: EditFinder) -> PoemDocument:
    """Return the poem with the edits applied to the title and every line."""
    return replace(
        poem,
        title=apply_to_text(poem.title, find_edits),
        lines=[_apply_to_line(line, find_edits) for line in poem.lines],
    )
