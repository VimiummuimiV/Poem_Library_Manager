"""Plain data shared by the analysis, the library and the export."""

from dataclasses import dataclass, field
from pathlib import Path

from core.text.poem_text import is_generic_heading

DEFAULT_FONT_FAMILY = "Fira Sans"
DEFAULT_FONT_SIZE = 13.0
# the DOCX "category" property that marks a compiled collection
COLLECTION_CATEGORY = "PoemLibraryCollection"


@dataclass
class PoemOccurrence:
    """One poem block found in a source TXT file."""

    path: Path
    heading: str
    text: str
    block_number: int
    language: str = "Other"


@dataclass(frozen=True)
class TextStyle:
    """Formatting that differs from the document default; empty values mean the default."""

    family: str = ""
    size: float = 0.0
    bold: bool = False
    italic: bool = False
    underline: bool = False
    strike: bool = False
    color: str = ""
    highlight: str = ""


@dataclass(frozen=True)
class Run:
    """A piece of a line with one formatting."""

    text: str
    style: TextStyle = TextStyle()


@dataclass(frozen=True)
class Line:
    """One line of a poem; an empty line separates stanzas."""

    runs: tuple[Run, ...] = ()
    alignment: str = ""
    page_break: bool = False  # the line starts a new page
    split_allowed: bool = False  # on the first line of a stanza: it may be torn between pages, else it stays whole

    @property
    def text(self) -> str:
        """The text without formatting."""
        return "".join(run.text for run in self.runs)


@dataclass
class PoemDocument:
    """A poem: an optional title and formatted lines, plus what is needed to save it back."""

    title: str
    lines: list[Line] = field(default_factory=list)
    font_family: str = DEFAULT_FONT_FAMILY
    font_size: float = DEFAULT_FONT_SIZE
    title_font_family: str = DEFAULT_FONT_FAMILY
    has_unsupported_content: bool = False
    encoding: str = "utf-8"
    newline: str = "\n"
    is_collection: bool = False

    @property
    def body(self) -> str:
        """The lines as plain text."""
        return "\n".join(line.text for line in self.lines)

    @property
    def plain_text(self) -> str:
        """The title, an empty line and the body, as copied to the clipboard; empty for an empty poem."""
        return "\n\n".join(part for part in (self.title.strip(), self.body.strip("\n")) if part)

    @classmethod
    def from_text(cls, title: str, body: str) -> "PoemDocument":
        """Build an unformatted poem."""
        return cls(title, [Line((Run(text),) if text else ()) for text in body.split("\n")] if body else [])

    @classmethod
    def from_occurrence(cls, occurrence: PoemOccurrence) -> "PoemDocument":
        """Build the document of a poem found in a TXT file; decorative headings become no title."""
        title = "" if is_generic_heading(occurrence.heading) else occurrence.heading
        return cls.from_text(title, occurrence.text)
