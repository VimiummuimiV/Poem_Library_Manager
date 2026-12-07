"""Settings and helpers shared by the exporters of a collection to other formats."""
import re
from dataclasses import dataclass
from xml.sax.saxutils import escape

from core.models import DEFAULT_FONT_SIZE, Line, PoemDocument
from core.text.poem_text import PROOFING, detect_language

PLACEMENT_NEW_PAGE = "new_page"
PLACEMENT_CONTINUOUS = "continuous"
PLACEMENT_KEEP_TOGETHER = "keep_together"
# (key, label) in the order of the dialog
PLACEMENTS = (
    (PLACEMENT_NEW_PAGE, "Каждый стих с новой страницы"),
    (PLACEMENT_CONTINUOUS, "Подряд, через два отступа"),
    (PLACEMENT_KEEP_TOGETHER, "Подряд, стих целиком на странице"),
)
PAGE_SIZES_MM = {
    "A4": (210.0, 297.0), "A5": (148.0, 210.0), "A6": (105.0, 148.0), "B5": (176.0, 250.0), "Letter": (215.9, 279.4),
}
GAP_LINES = 2
LINE_HEIGHT_FACTOR = 1.25
STANZA_GAP_POINTS = 12.0
POINTS_PER_CM = 72 / 2.54
POINTS_PER_MM = 72 / 25.4
UNTITLED = "Без названия"
CONTENTS_HEADING = "Содержание"
_INVALID_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f]")


@dataclass(frozen=True)
class ExportFormat:
    """One output format; `paged` formats have pages, so they take the page size, the numbers and the placement."""

    key: str
    label: str
    suffix: str
    paged: bool


FORMATS = (
    ExportFormat("pdf", "PDF", ".pdf", True),
    ExportFormat("idml", "IDML", ".idml", True),
    ExportFormat("epub", "EPUB", ".epub", False),
    ExportFormat("fb2", "FB2", ".fb2", False),
    ExportFormat("html", "HTML", ".html", True),
    ExportFormat("txt", "TXT", ".txt", False),
)


@dataclass(frozen=True)
class ExportOptions:
    """What the exported book looks like; the margins are in centimeters: top, bottom, left, right."""

    margins_cm: tuple[float, float, float, float]
    author: str = ""
    page_size: str = "A4"
    page_numbers: bool = True
    placement: str = PLACEMENT_NEW_PAGE
    titles: bool = True
    contents: bool = False
    contents_at_end: bool = False
    blank_after_title: bool = True

    @property
    def page_points(self) -> tuple[float, float]:
        """Width and height of a page in points."""
        width, height = PAGE_SIZES_MM[self.page_size]
        return width * POINTS_PER_MM, height * POINTS_PER_MM

    @property
    def margins_points(self) -> tuple[float, float, float, float]:
        """Top, bottom, left and right margins in points."""
        return tuple(value * POINTS_PER_CM for value in self.margins_cm)


_INDENT_SPACES_PER_TAB = 4
NO_BREAK_SPACE = "\u00a0"


def indent_text(text: str) -> str:
    """Make the indent of a line stay visible where leading spaces collapse: tabs and spaces become no-break spaces."""
    body = text.lstrip(" \t")
    indent = text[: len(text) - len(body)]
    return NO_BREAK_SPACE * (indent.count(" ") + _INDENT_SPACES_PER_TAB * indent.count("\t")) + body


def xml_text(text: str) -> str:
    """Escape text for XML and drop the characters XML cannot hold."""
    return escape(_INVALID_XML.sub("", text))


def poem_title(poem: PoemDocument) -> str:
    """The title of a poem, or a stand-in for an untitled one."""
    return poem.title.strip() or UNTITLED


def book_size(poems: list[PoemDocument]) -> float:
    """The size of the body text: the one of the first poem."""
    return poems[0].font_size if poems else DEFAULT_FONT_SIZE


def book_language(poems: list[PoemDocument]) -> str:
    """The language tag of the book by the script of its first poem with text."""
    for poem in poems:
        if poem.body.strip():
            return PROOFING.get(detect_language(poem.body), PROOFING["Latin"])[0]
    return PROOFING["Latin"][0]


def split_stanzas(lines: list[Line]) -> list[list[Line]]:
    """Stanzas: the lines between empty lines."""
    stanzas: list[list[Line]] = []
    current: list[Line] = []
    for line in lines:
        if line.text.strip():
            current.append(line)
        elif current:
            stanzas.append(current)
            current = []
    if current:
        stanzas.append(current)
    return stanzas


def alignment_groups(stanza: list[Line]) -> list[list[Line]]:
    """A stanza cut where the alignment changes, so that every piece has one alignment."""
    groups: list[list[Line]] = []
    for line in stanza:
        if groups and groups[-1][0].alignment == line.alignment:
            groups[-1].append(line)
        else:
            groups.append([line])
    return groups
