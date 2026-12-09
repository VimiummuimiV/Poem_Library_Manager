"""A collection as an FB2 e-book, the format of many readers of Russian books."""

import uuid
from datetime import date
from pathlib import Path

from core.models import PoemDocument
from core.storage.book_export.export_options import (
    ExportOptions,
    alignment_groups,
    book_language,
    indent_text,
    poem_title,
    split_stanzas,
    xml_text,
)

_UNKNOWN_AUTHOR = "Автор не указан"


def _verse(line) -> str:
    pieces = []
    for number, run in enumerate(line.runs):
        piece = xml_text(indent_text(run.text) if number == 0 else run.text)
        for flag, tag in (
            (run.style.bold, "strong"),
            (run.style.italic, "emphasis"),
            (run.style.strike, "strikethrough"),
        ):
            if flag:
                piece = f"<{tag}>{piece}</{tag}>"
        pieces.append(piece)
    return f"<v>{''.join(pieces)}</v>"


def export_fb2(poems: list[PoemDocument], title: str, target: Path, options: ExportOptions) -> None:
    """Write the book: a section with a title and a `poem` of stanzas for every poem."""
    sections = []
    for poem in poems:
        heading = f"<title><p>{xml_text(poem_title(poem))}</p></title>\n" if options.titles else ""
        stanzas = "\n".join(
            "<stanza>" + "".join(_verse(line) for line in group) + "</stanza>"
            for stanza in split_stanzas(poem.lines)
            for group in alignment_groups(stanza)
        )
        sections.append(f"<section>\n{heading}<poem>\n{stanzas}\n</poem>\n</section>")
    author = xml_text(options.author or _UNKNOWN_AUTHOR)
    document = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<FictionBook xmlns="http://www.gribuser.ru/xml/fictionbook/2.0" xmlns:l="http://www.w3.org/1999/xlink">\n'
        "<description>\n<title-info>\n<genre>poetry</genre>\n"
        f"<author><nickname>{author}</nickname></author>\n<book-title>{xml_text(title)}</book-title>\n"
        f"<lang>{book_language(poems)[:2]}</lang>\n</title-info>\n"
        f"<document-info>\n<author><nickname>Poem Library Manager</nickname></author>\n"
        f'<date value="{date.today().isoformat()}">{date.today().isoformat()}</date>\n'
        f"<id>{uuid.uuid4()}</id>\n<version>1.0</version>\n</document-info>\n</description>\n"
        f"<body>\n<title><p>{xml_text(title)}</p></title>\n" + "\n".join(sections) + "\n</body>\n</FictionBook>\n"
    )
    target.write_text(document, encoding="utf-8")
