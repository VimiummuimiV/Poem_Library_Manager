"""A collection: one DOCX file compiled from several poems, each under its own heading."""
import zipfile
from dataclasses import dataclass, replace
from pathlib import Path
from xml.etree import ElementTree

from docx import Document
from docx.shared import Pt

from core.models import COLLECTION_CATEGORY, DEFAULT_FONT_FAMILY, DEFAULT_FONT_SIZE, Line, PoemDocument
from core.storage.docx_files import (
    TITLE_STYLE, base_font, body_lines, free_parsed_documents, new_document, save_document, write_body,
)
from core.storage.numbering import split_number
from core.storage.poem_files import POEM_SUFFIX, read_poem
from core.text.batch_plan import SCRIPT_FINDERS
from core.text.poem_text import display_title
from core.text.rich_edit import apply_to_poem, apply_to_text

COLLECTIONS_FOLDER = "Сборники"
COLLECTION_PREFIX = "Сборник"
_CONTENTS_HEADING = "Содержание"
_CORE_PROPERTIES = "docProps/core.xml"
_CATEGORY_TAG = "{http://schemas.openxmlformats.org/package/2006/metadata/core-properties}category"


@dataclass
class CollectionOptions:
    """How a collection looks."""

    titles: bool = True
    contents: bool = True
    page_breaks: bool = True
    script: str = ""  # "Latin" or "Cyrillic" writes every poem in it; empty keeps the script of each


def is_collection(path: Path) -> bool:
    """True for a DOCX file compiled by the program."""
    if path.suffix.lower() != POEM_SUFFIX:
        return False
    try:
        with zipfile.ZipFile(path) as archive:
            properties = ElementTree.fromstring(archive.read(_CORE_PROPERTIES))
    except (OSError, KeyError, zipfile.BadZipFile, ElementTree.ParseError):
        return False
    return properties.findtext(_CATEGORY_TAG) == COLLECTION_CATEGORY


def free_collection_path(folder: Path, name: str) -> Path:
    """Return folder/name_1.docx, _2 and so on: the first one not in use."""
    number = 1
    while (path := folder / f"{name}_{number}{POEM_SUFFIX}").exists():
        number += 1
    return path


def _heading_text(poem: PoemDocument, path: Path, script: str = "") -> str:
    text = poem.title.strip() or display_title("", poem.body) or split_number(path.stem)[1]
    return apply_to_text(text, SCRIPT_FINDERS[script]) if script and not poem.title.strip() else text


def _in_own_font(poem: PoemDocument) -> list[Line]:
    """Make the default font of a poem explicit where it differs from the font of the collection."""
    family = poem.font_family if poem.font_family != DEFAULT_FONT_FAMILY else ""
    size = poem.font_size if poem.font_size != DEFAULT_FONT_SIZE else 0.0
    if not family and not size:
        return poem.lines
    return [
        replace(line, runs=tuple(
            replace(run, style=replace(run.style, family=run.style.family or family, size=run.style.size or size))
            for run in line.runs
        ))
        for line in poem.lines
    ]


def write_collection(path: Path, name: str, sources: list[Path], options: CollectionOptions) -> None:
    """Compile the poems, in the given order, into the collection file."""
    # Read one file at a time and free the lxml tree; only pure PoemDocument objects stay.
    poems: list[tuple[Path, PoemDocument]] = []
    for count, source in enumerate(sources, 1):
        poem = read_poem(source)
        if options.script:
            poem = apply_to_poem(poem, SCRIPT_FINDERS[options.script])
        poems.append((source, poem))
        free_parsed_documents(count)
    free_parsed_documents(0)
    document = new_document(DEFAULT_FONT_FAMILY, DEFAULT_FONT_SIZE)
    document.core_properties.category = COLLECTION_CATEGORY
    document.core_properties.title = name
    document.add_paragraph(name, style="Title")
    if options.contents:
        document.add_paragraph().add_run(_CONTENTS_HEADING).bold = True
        for number, (source, poem) in enumerate(poems, 1):
            entry = document.add_paragraph(f"{number}. {_heading_text(poem, source, options.script)}")
            entry.paragraph_format.space_after = Pt(0)
    for number, (source, poem) in enumerate(poems):
        heading = document.add_paragraph(style=TITLE_STYLE)
        # a hidden heading still tells the poems apart
        heading.add_run(_heading_text(poem, source, options.script)).font.hidden = not options.titles or None
        starts_page = options.page_breaks and (number > 0 or options.contents)
        heading.paragraph_format.page_break_before = starts_page or None
        write_body(document, _in_own_font(poem))
    path.parent.mkdir(parents=True, exist_ok=True)
    save_document(document, path)
    del document
    free_parsed_documents(0)


def read_collection(path: Path) -> list[PoemDocument]:
    """Return the poems of a collection in their order."""
    document = Document(str(path))
    font_family, font_size = base_font(document)
    sections: list[tuple[str, list]] = []
    for paragraph in document.paragraphs:
        if paragraph.style.name == TITLE_STYLE:
            sections.append((paragraph.text.strip(), []))
        elif sections:
            sections[-1][1].append(paragraph)
    poems = [
        PoemDocument(title, body_lines(paragraphs, font_family, font_size), font_family, font_size)
        for title, paragraphs in sections
    ]
    del document
    free_parsed_documents(0)
    return poems
