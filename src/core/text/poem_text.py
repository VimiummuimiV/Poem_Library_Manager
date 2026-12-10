"""Reading and splitting TXT files, normalizing and classifying poem text."""

import codecs
import re
import unicodedata
from pathlib import Path
from typing import NamedTuple

from core.text.diacritics import CEDILLA_TO_COMMA
from helpers.files import safe_filename

LANGUAGES = ("Latin", "Cyrillic", "Mixed", "Other")
_WORD_TOKEN = re.compile(r"[^\W\d_]+(?:[-’'][^\W\d_]+)*", re.UNICODE)


class TextStatistics(NamedTuple):
    """Counts of words, characters, lines and stanzas in a text."""

    words: int
    characters: int
    characters_without_whitespace: int
    lines: int
    nonempty_lines: int
    stanzas: int


def text_statistics(text: str) -> TextStatistics:
    """Count words and the visible structure of a poem body."""
    lines = text.splitlines()
    nonempty_lines = sum(bool(line.strip()) for line in lines)
    stanzas = sum(
        bool(line.strip()) and (number == 0 or not lines[number - 1].strip())
        for number, line in enumerate(lines)
    )
    return TextStatistics(
        len(_WORD_TOKEN.findall(text)),
        len(text),
        sum(not character.isspace() for character in text),
        len(lines),
        nonempty_lines,
        stanzas,
    )
# script: (the language code shown in the status bar, what the program and Word do with it)
PROOFING = {
    "Latin": (
        "ro-RO",
        "Орфография проверяется по румынскому словарю. В DOCX записывается ro-RO, поэтому Word не подчёркивает слова.",
    ),
    "Cyrillic": (
        "ro-Cyrl-MD",
        "Молдавская кириллица (это не ru-RU: русский язык здесь не используется). Орфографию не проверяет ни "
        "программа, "
        "ни Word, поэтому в DOCX проверка отключена.",
    ),
    "Mixed": (
        "ro-RO + ro-Cyrl-MD",
        "Смешанный текст: программа проверяет только латинские слова; в DOCX проверка отключена.",
    ),
}
_LINE_BREAKS = re.compile("[\n\u2028\u2029]")
_CYRILLIC_LETTERS = re.compile(r"[\u0400-\u0481\u048a-\u052f]")
_LATIN_LETTERS = re.compile(r"[A-Za-z\xc0-\xd6\xd8-\xf6\xf8-\u024f\u1e00-\u1eff]")


def normalize_poem(text: str) -> str:
    """Normalize typography and spacing but keep words, punctuation and line order."""
    text = unicodedata.normalize("NFKC", text).casefold().replace("\u00a0", " ")
    text = text.translate(CEDILLA_TO_COMMA)
    text = text.replace("\u2018", "'").replace("\u2019", "'")
    text = text.replace("\u201c", '"').replace("\u201d", '"')
    text = re.sub(r"[‐‑‒–—―]", "-", text)
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    return "\n".join(lines)


def detect_language(text: str) -> str:
    """Classify by the dominant alphabetic script: Latin, Cyrillic, Mixed or Other."""
    cyrillic, latin = len(_CYRILLIC_LETTERS.findall(text)), len(_LATIN_LETTERS.findall(text))

    if cyrillic == 0 and latin == 0:
        return "Other"
    if cyrillic > latin:
        return "Cyrillic"
    if latin > cyrillic:
        return "Latin"
    return "Mixed"


def count_selected_lines(selection: str) -> tuple[int, int]:
    """Return the lines a selection spans (empty ones count, as in Sublime Text) and how many of them have text."""
    if not selection:
        return 0, 0
    lines = _LINE_BREAKS.split(selection)
    if len(lines) > 1 and not lines[-1]:
        lines.pop()  # the selection ends where the next line begins: that line holds nothing selected
    return len(lines), sum(bool(line.strip()) for line in lines)


def read_txt(path: Path) -> tuple[str, str]:
    """Read a TXT file and return its text and the encoding it was decoded with."""
    data = path.read_bytes()
    for encoding in ("utf-8-sig", "cp1251", "cp1252"):
        try:
            text = data.decode(encoding)
        except UnicodeDecodeError:
            continue
        if encoding == "utf-8-sig" and not data.startswith(codecs.BOM_UTF8):
            encoding = "utf-8"
        return text, encoding
    return data.decode("latin-1"), "latin-1"


def split_poems(text: str) -> list[tuple[str, str, int, int]]:
    """
    Split text into poems; two or more empty lines delimit blocks.
    The first non-empty line of a block is its heading, the rest is the poem.
    Returns (heading, poem, first_line, last_line) with 0-based source line numbers.
    """
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    blocks: list[list[tuple[int, str]]] = []
    current: list[tuple[int, str]] = []
    empty_count = 0

    for number, line in enumerate(lines):
        if not line.strip():
            empty_count += 1
            if empty_count >= 2:
                if current:
                    blocks.append(current)
                    current = []
            elif current:
                current.append((number, ""))
        else:
            empty_count = 0
            current.append((number, line.rstrip()))

    if current:
        blocks.append(current)

    poems: list[tuple[str, str, int, int]] = []
    for block in blocks:
        while block and not block[0][1]:
            block.pop(0)
        while block and not block[-1][1]:
            block.pop()

        if len(block) < 2:
            continue

        heading = block[0][1].strip()
        poem_text = "\n".join(line for _, line in block[1:]).strip()
        if poem_text:
            poems.append((heading, poem_text, block[0][0], block[-1][0]))

    return poems


def is_generic_heading(heading: str) -> bool:
    """Treat empty and decorative headings (***, ---) as untitled."""
    return not any(character.isalnum() for character in heading)


def display_title(heading: str, text: str) -> str:
    """Return the heading, or the first poem line when the poem is untitled."""
    if not is_generic_heading(heading):
        return heading
    return next((line.strip() for line in text.splitlines() if line.strip()), "")


def file_stem(heading: str, text: str) -> str:
    """Return the file name (without extension) a poem is stored under."""
    return safe_filename(display_title(heading, text), "Poem")
