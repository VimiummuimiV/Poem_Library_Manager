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


def apply_to_line(line: Line, find_edits: EditFinder) -> Line:
    """Return one line with edits applied while keeping its character formatting."""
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


def with_fonts(poem: PoemDocument, title_family: str | None, body_family: str | None) -> PoemDocument:
    """Return the poem in the new fonts (None keeps one); bold, italic, size and color stay as they are."""
    if body_family is not None:
        lines = [
            replace(line, runs=tuple(replace(run, style=replace(run.style, family="")) for run in line.runs))
            for line in poem.lines
        ]
        poem = replace(poem, font_family=body_family, lines=lines)
    return poem if title_family is None else replace(poem, title_font_family=title_family)


def apply_to_poem(poem: PoemDocument, find_edits: EditFinder) -> PoemDocument:
    """Return the poem with the edits applied to the title and every line."""
    return replace(
        poem,
        title=apply_to_text(poem.title, find_edits),
        lines=[apply_to_line(line, find_edits) for line in poem.lines],
    )
