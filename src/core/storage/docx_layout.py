"""A DOCX file as Word lays it out: the page, and every paragraph with the formatting its styles give it."""

from dataclasses import dataclass, replace
from pathlib import Path

from docx import Document
from docx.oxml.ns import nsmap, qn
from lxml import etree

from core.models import Line, PoemDocument, Run
from core.storage.docx_files import build_document
from core.storage.poem_files import is_text_file, read_poem

_TWIPS_PER_POINT = 20
_LINE_UNITS = 240  # "auto" line spacing: this many make one line
_DEFAULT_FONT_SIZE = 10.0  # of Word, when a file names none
_DEFAULT_PAGE = (595.3, 841.9, 72.0, 72.0, 72.0, 72.0)
_OFF_VALUES = ("0", "false", "off", "none")
_LINE_BREAK = "\u2028"
_HIGHLIGHT_COLOR = "#ffff00"
_ALIGNMENTS = {"center": "center", "right": "right", "end": "right", "both": "justify", "distribute": "justify"}
# every run of a paragraph, those inside hyperlinks and insertions too
_RUNS = etree.XPath("w:r | w:hyperlink/w:r | w:ins/w:r | w:smartTag/w:r", namespaces=nsmap)


@dataclass(frozen=True)
class _PageSetup:
    """Size and margins of a page in points."""

    width: float
    height: float
    left: float
    top: float
    right: float
    bottom: float


@dataclass(frozen=True)
class PrintRun:
    """Text with one look; a line break inside it is U+2028."""

    text: str
    family: str
    size: float
    bold: bool = False
    italic: bool = False
    underline: bool = False
    strike: bool = False
    color: str = ""
    highlight: str = ""


@dataclass(frozen=True)
class PrintParagraph:
    """One paragraph; lengths are in points, `line_rule` and `line` are the line spacing of Word."""

    runs: tuple[PrintRun, ...]
    mark: PrintRun  # gives an empty paragraph its height
    alignment: str = ""
    space_before: float = 0.0
    space_after: float = 0.0
    line_rule: str = "auto"
    line: float = 1.0  # lines for "auto", else points
    keep_together: bool = False
    keep_next: bool = False
    widow_control: bool = False
    break_before: bool = False
    border_width: float = 0.0  # a rule under the paragraph, as the Title style of a collection has
    border_space: float = 0.0
    border_color: str = ""

    @property
    def border_height(self) -> float:
        """The room the rule takes under the last line."""
        return self.border_width + self.border_space


@dataclass(frozen=True)
class PrintDocument:
    """What is printed of one file."""

    page: _PageSetup
    paragraphs: tuple[PrintParagraph, ...]
    has_omitted_content: bool = False  # tables and pictures

    @property
    def has_text(self) -> bool:
        """False for a file with nothing to print."""
        return any(run.text.strip() for paragraph in self.paragraphs for run in paragraph.runs)


def _attribute(layers, tag: str, name: str, default: str = "") -> str:
    """The attribute of the first layer of properties that has it; the nearest layer comes first."""
    for layer in layers:
        element = layer.find(qn(tag))
        if element is not None:
            value = element.get(qn(name))
            if value is not None:
                return value
    return default


def _flag(layers, tag: str) -> bool:
    for layer in layers:
        element = layer.find(qn(tag))
        if element is not None:
            return element.get(qn("w:val"), "true") not in _OFF_VALUES
    return False


def _points(value: str, default: float = 0.0) -> float:
    return int(value) / _TWIPS_PER_POINT if value else default


class _Styles:
    """The styles of a document, resolved through their parents and the document defaults."""

    def __init__(self, document):
        element = document.styles.element
        self._styles = {style.get(qn("w:styleId")): style for style in element.findall(qn("w:style"))}
        self._default_paragraph = next(
            (
                identifier
                for identifier, style in self._styles.items()
                if style.get(qn("w:type")) == "paragraph" and style.get(qn("w:default")) in ("1", "true")
            ),
            "",
        )
        self._paragraph_defaults = element.findall(f"{qn('w:docDefaults')}/{qn('w:pPrDefault')}/{qn('w:pPr')}")
        self._run_defaults = element.findall(f"{qn('w:docDefaults')}/{qn('w:rPrDefault')}/{qn('w:rPr')}")
        self._chains: dict[tuple[str, str], list] = {}

    def _chain(self, identifier: str, tag: str) -> list:
        key = (identifier, tag)
        if key not in self._chains:
            layers, seen = [], set()
            while identifier in self._styles and identifier not in seen:
                seen.add(identifier)
                style = self._styles[identifier]
                properties = style.find(qn(tag))
                if properties is not None:
                    layers.append(properties)
                parent = style.find(qn("w:basedOn"))
                identifier = "" if parent is None else parent.get(qn("w:val"))
            self._chains[key] = layers
        return self._chains[key]

    def _paragraph_layers(self, properties, style: str) -> list:
        """The paragraph properties that count, the nearest first."""
        own = [] if properties is None else [properties]
        return own + self._chain(style, "w:pPr") + self._paragraph_defaults

    def _run_layers(self, properties, paragraph_style: str) -> list:
        """The run properties that count, the nearest first."""
        own = []
        if properties is not None:
            character_style = properties.find(qn("w:rStyle"))
            own = [properties]
            if character_style is not None:
                own += self._chain(character_style.get(qn("w:val")), "w:rPr")
        return own + self._chain(paragraph_style, "w:rPr") + self._run_defaults

    def _look(self, layers, text: str) -> PrintRun:
        """The run of the text with the resolved properties."""
        size = _attribute(layers, "w:sz", "w:val")
        points = int(size) / 2 if size else _DEFAULT_FONT_SIZE
        color = _attribute(layers, "w:color", "w:val", "auto")
        fill = _attribute(layers, "w:shd", "w:fill", "auto")
        highlight = f"#{fill}" if fill != "auto" else ""
        if not highlight and _attribute(layers, "w:highlight", "w:val", "none") != "none":
            highlight = _HIGHLIGHT_COLOR
        return PrintRun(
            text,
            _attribute(layers, "w:rFonts", "w:ascii"),
            points,
            bold=_flag(layers, "w:b"),
            italic=_flag(layers, "w:i"),
            underline=_attribute(layers, "w:u", "w:val", "none") != "none",
            strike=_flag(layers, "w:strike") or _flag(layers, "w:dstrike"),
            color="" if color == "auto" else f"#{color}",
            highlight=highlight,
        )


def _run_pieces(run) -> list[str]:
    """The text of a run, cut where a page break stands in it."""
    pieces = [""]
    for child in run:
        if child.tag == qn("w:t"):
            pieces[-1] += child.text or ""
        elif child.tag == qn("w:tab"):
            pieces[-1] += "\t"
        elif child.tag == qn("w:noBreakHyphen"):
            pieces[-1] += "\u2011"
        elif child.tag == qn("w:cr") or (child.tag == qn("w:br") and child.get(qn("w:type")) is None):
            pieces[-1] += _LINE_BREAK
        elif child.tag == qn("w:br") and child.get(qn("w:type")) == "page":
            pieces.append("")
    return pieces


def _paragraphs(element, styles: _Styles) -> list[PrintParagraph]:
    """The paragraph as Word shows it: more than one when a page break stands inside, none when it is hidden."""
    properties = element.find(qn("w:pPr"))
    named = None if properties is None else properties.find(qn("w:pStyle"))
    style = styles._default_paragraph if named is None else named.get(qn("w:val"))
    layers = styles._paragraph_layers(properties, style)
    mark_properties = None if properties is None else properties.find(qn("w:rPr"))
    mark_layers = styles._run_layers(mark_properties, style)

    parts: list[list[PrintRun]] = [[]]
    runs = _RUNS(element)
    hidden = 0
    for run in runs:
        run_layers = styles._run_layers(run.find(qn("w:rPr")), style)
        if _flag(run_layers, "w:vanish"):
            hidden += 1
            continue
        for number, text in enumerate(_run_pieces(run)):
            if number:
                parts.append([])
            if text:
                parts[-1].append(styles._look(run_layers, text))
    if runs and hidden == len(runs):  # LibreOffice collapses a paragraph of hidden text, space included
        return []

    line_value = _attribute(layers, "w:spacing", "w:line")
    line_rule = _attribute(layers, "w:spacing", "w:lineRule", "auto")
    line = 1.0
    if line_value:
        line = int(line_value) / (_LINE_UNITS if line_rule == "auto" else _TWIPS_PER_POINT)
    border = {}
    for layer in layers:
        bottom = layer.find(f"{qn('w:pBdr')}/{qn('w:bottom')}")
        if bottom is not None:
            if bottom.get(qn("w:val")) not in _OFF_VALUES + ("nil",):
                color = bottom.get(qn("w:color"), "auto")
                border = {
                    "border_width": int(bottom.get(qn("w:sz"), "4")) / 8,
                    "border_space": float(bottom.get(qn("w:space"), "0")),
                    "border_color": "" if color == "auto" else f"#{color}",
                }
            break
    paragraph = PrintParagraph(
        tuple(parts[0]),
        styles._look(mark_layers, ""),
        alignment=_ALIGNMENTS.get(_attribute(layers, "w:jc", "w:val"), ""),
        space_before=_points(_attribute(layers, "w:spacing", "w:before")),
        space_after=_points(_attribute(layers, "w:spacing", "w:after")),
        line_rule=line_rule,
        line=line,
        keep_together=_flag(layers, "w:keepLines"),
        keep_next=_flag(layers, "w:keepNext"),
        widow_control=_flag(layers, "w:widowControl"),
        break_before=_flag(layers, "w:pageBreakBefore"),
        **border,
    )
    result = [paragraph]
    for runs_after_break in parts[1:]:
        result[-1] = replace(result[-1], space_after=0.0, keep_next=False)
        result.append(replace(paragraph, runs=tuple(runs_after_break), space_before=0.0, break_before=True))
    return result


def _page_setup(document) -> _PageSetup:
    section = document.sections[0]
    values = (
        section.page_width,
        section.page_height,
        section.left_margin,
        section.top_margin,
        section.right_margin,
        section.bottom_margin,
    )
    return _PageSetup(*(default if value is None else abs(value.pt) for value, default in zip(values, _DEFAULT_PAGE)))


@dataclass(frozen=True)
class SheetRules:
    """How the DOCX files of the app lay a poem out; the sheets on the screen follow it."""

    page: _PageSetup
    title: PrintParagraph
    text: PrintParagraph  # a stanza
    blank: PrintParagraph  # an empty line after the one that parts the stanzas
    stanza_gap: float


def sheet_rules() -> SheetRules:
    """The rules, read from a document written as every poem is, with the page of the settings."""
    word = Line((Run("a"),))
    document = read_print_document(PoemDocument("a", [word, Line(), Line(), word]))
    title, ending, blank, text = document.paragraphs
    return SheetRules(document.page, title, text, blank, ending.space_after)


def read_print_document(source: Path | PoemDocument) -> PrintDocument:
    """Read a DOCX file as it is; a TXT file or an unsaved poem is laid out as the DOCX it would become."""
    if isinstance(source, PoemDocument):
        document = build_document(source)
    elif is_text_file(source):
        document = build_document(read_poem(source))
    else:
        document = Document(str(source))
    styles = _Styles(document)
    body = document.element.body
    paragraphs = tuple(
        paragraph for element in body.iterchildren(qn("w:p")) for paragraph in _paragraphs(element, styles)
    )
    result = PrintDocument(
        _page_setup(document),
        paragraphs,
        has_omitted_content=bool(document.tables or document.inline_shapes),
    )
    del document, styles, body
    return result
