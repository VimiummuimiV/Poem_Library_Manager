"""Reading and writing one poem as a DOCX file, keeping the text formatting."""

import gc
import re
from dataclasses import replace
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import nsmap, qn
from docx.shared import Pt, RGBColor
from docx.text.hyperlink import Hyperlink
from lxml import etree

from core.models import COLLECTION_CATEGORY, DEFAULT_FONT_FAMILY, DEFAULT_FONT_SIZE, Line, PoemDocument, Run, TextStyle
from core.page_format import chosen_page_mm
from core.text.poem_text import PROOFING, detect_language
from settings.config import config
from helpers.files import replacing

_BLACK = "#000000"
TITLE_STYLE = "Heading 1"

_TITLE_FONT_SIZE = Pt(16)
_COLLECT_EVERY = 10
_THEME_FONT_ATTRIBUTES = ("asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme")
_STYLE_KEY_TAGS = frozenset(
    qn(name)
    for name in (
        "w:rFonts",
        "w:sz",
        "w:b",
        "w:i",
        "w:u",
        "w:strike",
        "w:color",
        "w:highlight",
        "w:shd",
    )
)
# the text of a run as `Run.text` of python-docx reads it, which compiles this query anew on every call
_RUN_CONTENT = etree.XPath("w:br | w:cr | w:noBreakHyphen | w:ptab | w:t | w:tab", namespaces=nsmap)
_PAGE_BREAKS = etree.XPath("w:r/w:br[@w:type='page'] | w:hyperlink/w:r/w:br[@w:type='page']", namespaces=nsmap)
_BREAK_TAG = qn("w:br")
_BREAK_TYPE = qn("w:type")
_PAGE_BREAK_BEFORE = qn("w:pageBreakBefore")
_KEEP_LINES = qn("w:keepLines")
_VALUE = qn("w:val")
_OFF_VALUES = ("0", "false", "off")
_PAGE_BREAK = "\f"  # a page break inside the text of a run
_LINE_PARTS = re.compile("([\n\f])")
STANZA_GAP = Pt(12)
_TWIPS_PER_CM = 1440 / 2.54
_TWIPS_PER_MM = 1440 / 25.4
# page side -> setting, in centimeters
MARGIN_SETTINGS = {"top": "margin_top", "bottom": "margin_bottom", "left": "margin_left", "right": "margin_right"}
_ALIGNMENTS = {
    "left": WD_ALIGN_PARAGRAPH.LEFT,
    "center": WD_ALIGN_PARAGRAPH.CENTER,
    "right": WD_ALIGN_PARAGRAPH.RIGHT,
    "justify": WD_ALIGN_PARAGRAPH.JUSTIFY,
}
_ALIGNMENT_NAMES = {value: name for name, value in _ALIGNMENTS.items()}


def free_parsed_documents(count: int) -> None:
    """Call after each file of a long run: every few files free the DOCX trees that wait in reference cycles.

    Their memory is lxml's, which the garbage collector does not count, so alone it frees them too late.
    Pass 0 to force a collect (e.g. after the last file of a short batch).
    """
    if count == 0 or count % _COLLECT_EVERY == 0:
        gc.collect()


def _is_title(paragraph, paragraph_count: int) -> bool:
    if paragraph.style.name == TITLE_STYLE:
        return True
    runs = paragraph.runs
    return paragraph_count > 1 and bool(runs) and all(run.bold for run in runs) and "\n" not in paragraph.text


def _read_highlight(font, properties) -> str:
    shading = None if properties is None else properties.find(qn("w:shd"))
    fill = "" if shading is None else shading.get(qn("w:fill"), "")
    if fill and fill != "auto":
        return f"#{fill.lower()}"
    return "#ffff00" if font.highlight_color else ""


def _read_style(run, font_family: str, font_size: float) -> TextStyle:
    font = run.font
    family = font.name or ""
    font_size_value = font.size
    size = font_size_value.pt if font_size_value else 0.0
    color_format = font.color
    rgb = color_format.rgb if color_format.type is not None else None
    color = f"#{str(rgb).lower()}" if rgb is not None else ""
    properties = run._r.rPr
    return TextStyle(
        family="" if family == font_family else family,
        size=0.0 if size == font_size else size,
        bold=bool(font.bold),
        italic=bool(font.italic),
        underline=bool(font.underline),
        strike=bool(font.strike),
        # black is the ordinary text color; kept as "default" so it stays readable on dark paper
        color="" if color == _BLACK else color,
        highlight=_read_highlight(font, properties),
    )


def _style_key(properties) -> tuple:
    """Return only the run-property XML that can change the TextStyle we read."""
    if properties is None:
        return ()
    return tuple(
        (child.tag, tuple(child.attrib.items()))
        for child in properties
        if child.tag in _STYLE_KEY_TAGS
    )


def _cached_style(run, font_family: str, font_size: float, styles: dict[tuple, TextStyle]) -> TextStyle:
    """Return one shared style per set of formatting properties used by TextStyle."""
    key = _style_key(run._r.rPr)
    style = styles.get(key)
    if style is None:
        style = _read_style(run, font_family, font_size)
        styles[key] = style
    return style


def _is_on(element) -> bool:
    return element is not None and element.get(_VALUE, "true") not in _OFF_VALUES


def _paragraph_properties(paragraph) -> tuple[bool, bool]:
    """Whether the paragraph itself starts a page and whether its lines are kept together."""
    properties = paragraph._p.pPr
    if properties is None:
        return False, False
    return _is_on(properties.find(_PAGE_BREAK_BEFORE)), _is_on(properties.find(_KEEP_LINES))


def _run_text_with_breaks(run) -> str:
    """The text of a run with every page break written as a form feed."""
    return "".join(
        _PAGE_BREAK if item.tag == _BREAK_TAG and item.get(_BREAK_TYPE) == "page" else str(item)
        for item in _RUN_CONTENT(run._r)
    )


def _paragraph_lines(
    paragraph, font_family: str, font_size: float, styles: dict[tuple, TextStyle]
) -> tuple[list[Line], bool, bool]:
    """The lines of a paragraph, whether it has text and whether a page break ends it."""
    alignment = _ALIGNMENT_NAMES.get(paragraph.alignment, "")
    starts_page, keeps_together = _paragraph_properties(paragraph)
    has_breaks = bool(_PAGE_BREAKS(paragraph._p))
    lines: list[list[Run]] = []
    page_starts: list[bool] = []  # per finished line: a page starts with it
    current_runs: list[Run] = []
    has_text = False
    ends_with_break = False

    for item in paragraph.iter_inner_content():
        runs = item.runs if isinstance(item, Hyperlink) else (item,)
        for run in runs:
            text = _run_text_with_breaks(run) if has_breaks else "".join(map(str, _RUN_CONTENT(run._r)))
            if not text:
                continue
            has_text = has_text or bool(text.strip())
            style = _cached_style(run, font_family, font_size, styles)
            if "\n" not in text and _PAGE_BREAK not in text:
                current_runs.append(Run(text, style))
                ends_with_break = False
                continue
            for part in _LINE_PARTS.split(text):
                if part == "\n":
                    lines.append(current_runs)
                    page_starts.append(starts_page)
                    current_runs, starts_page = [], False
                elif part == _PAGE_BREAK:
                    if current_runs:
                        lines.append(current_runs)
                        page_starts.append(starts_page)
                        current_runs = []
                    starts_page = ends_with_break = True
                elif part:
                    current_runs.append(Run(part, style))
                    ends_with_break = False

    if not has_text:
        return [], False, ends_with_break
    if not (ends_with_break and not current_runs):
        lines.append(current_runs)
        page_starts.append(starts_page)
    result = [Line(_strip_end(runs), alignment, starts) for runs, starts in zip(lines, page_starts)]
    if not keeps_together:
        result[0] = replace(result[0], split_allowed=True)
    return result, True, ends_with_break


def _strip_end(runs: list[Run]) -> tuple[Run, ...]:
    while runs and not runs[-1].text.rstrip():
        runs.pop()
    if runs:
        runs[-1] = Run(runs[-1].text.rstrip(), runs[-1].style)
    return tuple(runs)


def _name_style_font(style, family: str) -> None:
    """Name the font of a style; the theme font of a heading style would win over the name in Word."""
    style.font.name = family
    fonts = style.element.rPr.rFonts
    for attribute in _THEME_FONT_ATTRIBUTES:
        fonts.attrib.pop(qn(f"w:{attribute}"), None)


def base_font(document) -> tuple[str, float]:
    """Return the default font family and size of a document."""
    normal = document.styles["Normal"].font
    return normal.name or DEFAULT_FONT_FAMILY, normal.size.pt if normal.size else DEFAULT_FONT_SIZE


def body_lines(paragraphs, font_family: str, font_size: float) -> list[Line]:
    """Return the poem lines of body paragraphs, without empty lines at the ends."""
    lines: list[Line] = []
    styles: dict[tuple, TextStyle] = {}
    gap_pending = False
    break_pending = False  # a page break ended the paragraph before: the next line starts the page
    for paragraph in paragraphs:
        paragraph_lines, has_text, ends_with_break = _paragraph_lines(paragraph, font_family, font_size, styles)
        if gap_pending:
            lines.append(Line())
        if has_text:
            if break_pending:
                paragraph_lines[0] = replace(paragraph_lines[0], page_break=True)
            lines.extend(paragraph_lines)
            gap_pending = bool(paragraph.paragraph_format.space_after)
            break_pending = ends_with_break
        elif ends_with_break:  # a paragraph of only a page break stays on its page
            gap_pending = False
            break_pending = True
        else:
            lines.append(Line(page_break=break_pending or _paragraph_properties(paragraph)[0]))
            gap_pending = False
            break_pending = False
    return _trimmed(lines)


def _trimmed(lines: list[Line]) -> list[Line]:
    lines = list(lines)
    while lines and not lines[0].text:
        lines.pop(0)
    while lines and not lines[-1].text:
        lines.pop()
    return lines


def read_docx(path: Path) -> PoemDocument:
    """Read a poem from a DOCX file (the first paragraph is the title when it is styled as one)."""
    document = Document(str(path))
    font_family, font_size = base_font(document)
    paragraphs = document.paragraphs
    title_font_family = document.styles[TITLE_STYLE].font.name or font_family
    title = ""
    if paragraphs and _is_title(paragraphs[0], len(paragraphs)):
        title = paragraphs[0].text.strip()
        paragraphs = paragraphs[1:]
    poem = PoemDocument(
        title,
        body_lines(paragraphs, font_family, font_size),
        font_family,
        font_size,
        title_font_family,
        has_unsupported_content=bool(document.tables or document.inline_shapes),
        is_collection=document.core_properties.category == COLLECTION_CATEGORY,
    )
    # Drop the reference so free_parsed_documents can reclaim the lxml tree.
    del document
    return poem


def _write_run(paragraph, run: Run):
    written = paragraph.add_run(run.text)
    style = run.style
    if style.family:
        written.font.name = style.family
    if style.size:
        written.font.size = Pt(style.size)
    written.bold = style.bold or None
    written.italic = style.italic or None
    written.underline = style.underline or None
    written.font.strike = style.strike or None
    if style.color:
        written.font.color.rgb = RGBColor.from_string(style.color.lstrip("#").upper())
    if style.highlight:
        shading = OxmlElement("w:shd")
        shading.set(qn("w:val"), "clear")
        shading.set(qn("w:fill"), style.highlight.lstrip("#").upper())
        written._element.get_or_add_rPr().append(shading)


def _write_paragraph(document, lines: list[Line]):
    paragraph = document.add_paragraph()
    if not lines[0].split_allowed:
        paragraph.paragraph_format.keep_together = True  # a stanza is not torn apart by a page break
    if lines[0].page_break:
        paragraph.paragraph_format.page_break_before = True
    if lines[0].alignment:
        paragraph.alignment = _ALIGNMENTS[lines[0].alignment]
    for number, line in enumerate(lines):
        if number:
            paragraph.add_run().add_break()
        for run in line.runs:
            _write_run(paragraph, run)
    return paragraph


def write_body(document, lines: list[Line]) -> None:
    """One paragraph per stanza, split where the alignment changes or a page starts; the first empty line is the stanza
    gap.
    """
    group: list[Line] = []
    gap_used = False
    for line in _trimmed(lines):
        if line.page_break and group:  # no gap at the end of the page before
            _write_paragraph(document, group)
            group = []
        if line.text:
            if group and group[0].alignment != line.alignment:
                _write_paragraph(document, group)
                group = []
            group.append(line)
            gap_used = False
        elif line.page_break:
            document.add_paragraph().paragraph_format.page_break_before = True
            gap_used = False
        elif group:
            _write_paragraph(document, group).paragraph_format.space_after = STANZA_GAP
            group = []
            gap_used = True
        elif gap_used:
            document.add_paragraph()
    if group:
        _write_paragraph(document, group).paragraph_format.space_after = STANZA_GAP


def new_document(font_family: str, font_size: float, title_font_family: str | None = None):
    """Return an empty document with the base font, the look of poem titles (bold, in the base font by default) and the
    page size and margins of the settings.
    """
    document = Document()
    _name_style_font(document.styles["Normal"], font_family)
    document.styles["Normal"].font.size = Pt(font_size)
    _name_style_font(document.styles[TITLE_STYLE], title_font_family or font_family)
    title_font = document.styles[TITLE_STYLE].font
    title_font.size = _TITLE_FONT_SIZE
    title_font.color.rgb = RGBColor(0, 0, 0)
    document.styles[TITLE_STYLE].paragraph_format.space_before = Pt(0)  # the title stands at the top margin
    set_page_setup(document.element)
    return document


def set_page_setup(document_element) -> bool:
    """Write the page size and the page margins of the settings into every section of a document tree; True when a
    value differed.
    """
    changed = False
    width, height = chosen_page_mm()  # the template of python-docx is Letter
    page_twips = {"w": round(width * _TWIPS_PER_MM), "h": round(height * _TWIPS_PER_MM)}
    for size in document_element.iter(qn("w:pgSz")):
        for attribute, value in page_twips.items():
            if size.get(qn(f"w:{attribute}")) != str(value):
                size.set(qn(f"w:{attribute}"), str(value))
                changed = True
    for margins in document_element.iter(qn("w:pgMar")):
        for side, setting in MARGIN_SETTINGS.items():
            value = str(round(config.get(setting) * _TWIPS_PER_CM))
            if margins.get(qn(f"w:{side}")) != value:
                margins.set(qn(f"w:{side}"), value)
                changed = True
    return changed


def mark_proofing_language(document) -> None:
    """Tell Word the language: Romanian for Latin text (the template says en-US), no proofing for Cyrillic, which Word
    cannot check.
    """
    defaults = document.styles.element.xpath("w:docDefaults/w:rPrDefault/w:rPr")[0]
    if detect_language("\n".join(paragraph.text for paragraph in document.paragraphs)) == "Latin":
        defaults.xpath("w:lang")[0].set(qn("w:val"), PROOFING["Latin"][0])
    else:
        defaults.get_or_add_noProof()


def save_document(document, path: Path) -> None:
    """Mark the proofing language and save through a temporary file, so a failure never damages an existing file."""
    mark_proofing_language(document)
    with replacing(path) as temporary:
        document.save(str(temporary))


def build_document(poem: PoemDocument):
    """Return the DOCX document of a poem, not saved yet."""
    document = new_document(poem.font_family, poem.font_size, poem.title_font_family)
    if poem.title.strip():
        document.add_paragraph(poem.title.strip(), style=TITLE_STYLE)
    write_body(document, poem.lines)
    return document


def write_docx(path: Path, poem: PoemDocument) -> None:
    """Write a poem to a DOCX file."""
    document = build_document(poem)
    save_document(document, path)
    # Drop the reference so free_parsed_documents can reclaim the lxml tree.
    del document
