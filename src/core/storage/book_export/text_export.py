"""A collection as one plain text file."""
from pathlib import Path

from core.models import PoemDocument
from core.storage.book_export.export_options import (
    CONTENTS_HEADING, ExportOptions, poem_title, split_stanzas,
)

_NEWLINE = "\r\n"
_POEM_GAP = 3  # empty lines between poems


def export_text(poems: list[PoemDocument], title: str, target: Path, options: ExportOptions) -> None:
    """Write the poems one after another: title, stanzas separated by an empty line."""
    parts = [title + (f"{_NEWLINE}{options.author}" if options.author else "")]
    entries = [f"{number}. {poem_title(poem)}" for number, poem in enumerate(poems, 1)]
    contents = _NEWLINE.join([CONTENTS_HEADING, "", *entries])
    if options.contents and not options.contents_at_end:
        parts.append(contents)
    for poem in poems:
        blocks = [poem_title(poem)] if options.titles else []
        if options.titles and options.blank_after_title:
            blocks.append("")
        stanzas = [_NEWLINE.join(line.text.rstrip() for line in stanza) for stanza in split_stanzas(poem.lines)]
        parts.append(_NEWLINE.join(blocks) + (_NEWLINE if blocks else "") + (_NEWLINE * 2).join(stanzas))
    if options.contents and options.contents_at_end:
        parts.append(contents)
    target.write_text((_NEWLINE * (_POEM_GAP + 1)).join(parts) + _NEWLINE, encoding="utf-8", newline="")
