"""Reading and writing one poem as a DOCX file."""
import os
import re
from dataclasses import dataclass
from pathlib import Path

from docx import Document
from docx.shared import Pt, RGBColor

from core.models import PoemOccurrence
from core.text.poem_text import is_generic_heading

_TITLE_STYLE = "Heading 1"
_TITLE_FONT_SIZE = Pt(16)
_BODY_FONT_NAME = "Times New Roman"
_BODY_FONT_SIZE = Pt(13)
_STANZA_GAP = Pt(12)
_STANZA_SEPARATOR = re.compile(r"\n(?:[ \t]*\n)+")


@dataclass
class PoemDocument:
    """A poem: an optional title and a body of lines, stanzas separated by an empty line."""

    title: str
    body: str

    @classmethod
    def from_occurrence(cls, occurrence: PoemOccurrence) -> "PoemDocument":
        """Build the document of a poem found in a TXT file; decorative headings become no title."""
        title = "" if is_generic_heading(occurrence.heading) else occurrence.heading
        return cls(title, occurrence.text)


def _is_title(paragraph, paragraph_count: int) -> bool:
    if paragraph.style.name == _TITLE_STYLE:
        return True
    runs = paragraph.runs
    return paragraph_count > 1 and bool(runs) and all(run.bold for run in runs) and "\n" not in paragraph.text


def read_poem_document(path: Path) -> PoemDocument:
    """Read a poem from a DOCX file (the first paragraph is the title when it is styled as one)."""
    paragraphs = Document(str(path)).paragraphs
    title = ""
    if paragraphs and _is_title(paragraphs[0], len(paragraphs)):
        title = paragraphs[0].text.strip()
        paragraphs = paragraphs[1:]
    stanzas = []
    for paragraph in paragraphs:
        lines = [line.rstrip() for line in paragraph.text.split("\n")]
        if any(lines):
            stanzas.append("\n".join(lines).strip("\n"))
    return PoemDocument(title, "\n\n".join(stanzas))


def write_poem_document(path: Path, poem: PoemDocument) -> None:
    """Write a poem to a DOCX file; a failure never damages an existing file."""
    document = Document()
    document.styles["Normal"].font.name = _BODY_FONT_NAME
    document.styles["Normal"].font.size = _BODY_FONT_SIZE
    title_font = document.styles[_TITLE_STYLE].font
    title_font.name = _BODY_FONT_NAME
    title_font.size = _TITLE_FONT_SIZE
    title_font.color.rgb = RGBColor(0, 0, 0)

    if poem.title.strip():
        document.add_paragraph(poem.title.strip(), style=_TITLE_STYLE)
    for stanza in _STANZA_SEPARATOR.split(poem.body.strip()):
        if stanza:
            document.add_paragraph(stanza).paragraph_format.space_after = _STANZA_GAP

    temp = path.with_name(path.name + ".tmp")
    try:
        document.save(str(temp))
        os.replace(temp, path)
    except Exception:
        temp.unlink(missing_ok=True)
        raise
