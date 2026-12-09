"""Reading and writing a poem file of any supported type: DOCX or TXT."""

from pathlib import Path

from core.models import PoemDocument
from core.storage.docx_files import read_docx, write_docx
from core.text.poem_text import read_txt
from helpers.files import replacing

POEM_SUFFIX = ".docx"
TEXT_SUFFIX = ".txt"


def is_text_file(path: Path) -> bool:
    """True for a plain text file, which has no title and no formatting."""
    return path.suffix.lower() == TEXT_SUFFIX


def read_poem(path: Path) -> PoemDocument:
    """Read a poem file."""
    if not is_text_file(path):
        return read_docx(path)
    text, encoding = read_txt(path)
    newline = "\r\n" if "\r\n" in text else "\n"
    poem = PoemDocument.from_text("", text.replace("\r\n", "\n").replace("\r", "\n"))
    poem.encoding, poem.newline = encoding, newline
    return poem


def write_poem(path: Path, poem: PoemDocument) -> None:
    """Write a poem file; a TXT file keeps its encoding unless the text no longer fits in it."""
    if not is_text_file(path):
        write_docx(path, poem)
        return
    text = poem.body.replace("\n", poem.newline)
    try:
        data = text.encode(poem.encoding)
    except UnicodeEncodeError:
        data = text.encode("utf-8")
    with replacing(path) as temporary:
        temporary.write_bytes(data)
