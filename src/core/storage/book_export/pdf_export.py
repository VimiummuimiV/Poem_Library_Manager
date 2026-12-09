"""A collection as a PDF with the page size, margins, page numbers and poem placement of the options."""

from io import BytesIO
from pathlib import Path

from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT, TA_RIGHT
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BaseDocTemplate,
    Flowable,
    Frame,
    KeepTogether,
    PageBreak,
    PageTemplate,
    Paragraph,
    Spacer,
)
from reportlab.platypus.tableofcontents import TableOfContents

from core.models import PoemDocument
from core.storage.book_export.export_options import (
    CONTENTS_HEADING,
    GAP_LINES,
    LINE_HEIGHT_FACTOR,
    PLACEMENT_KEEP_TOGETHER,
    PLACEMENT_NEW_PAGE,
    STANZA_GAP_POINTS,
    ExportOptions,
    alignment_groups,
    book_size,
    poem_title,
    split_stanzas,
    xml_text,
)
from core.storage.book_export.html_export import line_html
from helpers.data import get_resource_dir

_FONT = "FiraSans"
_FONT_FILES = {
    _FONT: "FiraSans-Regular",
    f"{_FONT}-Bold": "FiraSans-Bold",
    f"{_FONT}-Italic": "FiraSans-Italic",
    f"{_FONT}-BoldItalic": "FiraSans-BoldItalic",
}
_ALIGNMENTS = {"": TA_LEFT, "left": TA_LEFT, "center": TA_CENTER, "right": TA_RIGHT, "justify": TA_JUSTIFY}
_TITLE_SCALE = 1.4
_BOOK_TITLE_SCALE = 2.0
_PAGE_NUMBER_SIZE = 9
_PAGE_NUMBER_MINIMUM_BASE = 6.0


class _Anchor(Flowable):
    """An invisible mark at the start of a poem: the outline entry and the line of the contents point here."""

    def __init__(self, text: str, key: str):
        super().__init__()
        self.text = text
        self.key = key

    def wrap(self, available_width, available_height):
        """Take no room."""
        return 0, 0

    def draw(self):
        """Draw nothing."""


class _BookDocument(BaseDocTemplate):
    """Registers every poem in the outline and in the contents."""

    def afterFlowable(self, flowable):
        """Called by ReportLab after a flowable was placed."""
        if isinstance(flowable, _Anchor):
            self.canv.bookmarkPage(flowable.key)
            self.canv.addOutlineEntry(flowable.text, flowable.key, 0, 0)
            self.notify("TOCEntry", (0, xml_text(flowable.text), self.page, flowable.key))


def _register_fonts() -> None:
    if _FONT in pdfmetrics.getRegisteredFontNames():
        return
    folder = get_resource_dir("fonts")
    for name, file_stem in _FONT_FILES.items():
        pdfmetrics.registerFont(TTFont(name, str(folder / f"{file_stem}.ttf")))
    pdfmetrics.registerFontFamily(
        _FONT, normal=_FONT, bold=f"{_FONT}-Bold", italic=f"{_FONT}-Italic", boldItalic=f"{_FONT}-BoldItalic"
    )


def _styles(size: float, options: ExportOptions) -> dict[str, ParagraphStyle]:
    leading = size * LINE_HEIGHT_FACTOR

    def style(name: str, **values) -> ParagraphStyle:
        return ParagraphStyle(
            name,
            fontName=values.pop("fontName", _FONT),
            fontSize=values.pop("fontSize", size),
            leading=values.pop("leading", leading),
            **values,
        )

    styles = {
        "book": style(
            "book",
            fontName=f"{_FONT}-Bold",
            fontSize=size * _BOOK_TITLE_SCALE,
            leading=size * _BOOK_TITLE_SCALE * LINE_HEIGHT_FACTOR,
            alignment=TA_CENTER,
            spaceAfter=leading,
        ),
        "author": style("author", alignment=TA_CENTER, spaceAfter=leading),
        "heading": style(
            "heading",
            fontName=f"{_FONT}-Bold",
            fontSize=size * _TITLE_SCALE,
            leading=size * _TITLE_SCALE * LINE_HEIGHT_FACTOR,
            spaceAfter=leading,
        ),
        "title": style(
            "title",
            fontName=f"{_FONT}-Bold",
            fontSize=size * _TITLE_SCALE,
            leading=size * _TITLE_SCALE * LINE_HEIGHT_FACTOR,
            spaceBefore=0 if options.placement == PLACEMENT_NEW_PAGE else GAP_LINES * leading,
            spaceAfter=leading if options.blank_after_title else leading * 0.25,
            keepWithNext=1,
        ),
        "entry": style("entry"),
    }
    for name, alignment in _ALIGNMENTS.items():
        styles[f"line_{name}"] = style(f"line_{name}", alignment=alignment)
        styles[f"last_{name}"] = style(f"last_{name}", alignment=alignment, spaceAfter=STANZA_GAP_POINTS)
    return styles


def _poem_flowables(poem: PoemDocument, number: int, styles: dict[str, ParagraphStyle], options: ExportOptions) -> list:
    flowables: list = [_Anchor(poem_title(poem), f"poem-{number}")]
    if options.titles:
        flowables.append(Paragraph(xml_text(poem_title(poem)), styles["title"]))
    for stanza in split_stanzas(poem.lines):
        for group in alignment_groups(stanza):
            alignment = group[0].alignment
            paragraphs = [Paragraph(line_html(line, "strike"), styles[f"line_{alignment}"]) for line in group[:-1]]
            paragraphs.append(Paragraph(line_html(group[-1], "strike"), styles[f"last_{alignment}"]))
            flowables.append(
                KeepTogether(paragraphs)
            )  # a line never breaks away from its stanza, and the break comes between lines
    return flowables


def _contents_flowables(styles: dict[str, ParagraphStyle]) -> list:
    """The heading and the list of poems, filled in by the second pass of the build."""
    contents = TableOfContents()
    contents.levelStyles = [styles["entry"]]
    contents.dotsMinLevel = 0
    return [Paragraph(CONTENTS_HEADING, styles["heading"]), contents]


def _story(
    poems: list[PoemDocument], title: str, options: ExportOptions, styles: dict[str, ParagraphStyle]
) -> tuple[list, bool]:
    """The flowables of the whole book; also tells whether it has a contents list that needs a second pass."""
    story: list = [Paragraph(xml_text(title), styles["book"])]
    if options.author:
        story.append(Paragraph(xml_text(options.author), styles["author"]))
    contents_first = options.contents and not options.contents_at_end
    if contents_first:
        story += [Spacer(1, styles["entry"].leading), *_contents_flowables(styles)]
    if contents_first or options.placement == PLACEMENT_NEW_PAGE:
        story.append(PageBreak())
    for number, poem in enumerate(poems, 1):
        if number > 1 and options.placement == PLACEMENT_NEW_PAGE:
            story.append(PageBreak())
        flowables = _poem_flowables(poem, number, styles, options)
        if options.placement == PLACEMENT_KEEP_TOGETHER:
            story.append(KeepTogether(flowables))
        else:
            story.extend(flowables)
    if options.contents and options.contents_at_end:
        story += [PageBreak(), *_contents_flowables(styles)]
    return story, options.contents


def build_book(target, poems: list[PoemDocument], title: str, options: ExportOptions) -> int:
    """Lay the book out into a file or a buffer; returns the number of pages."""
    _register_fonts()
    width, height = options.page_points
    top, bottom, left, right = options.margins_points
    document = _BookDocument(
        target,
        pagesize=(width, height),
        topMargin=top,
        bottomMargin=bottom,
        leftMargin=left,
        rightMargin=right,
        title=title,
        author=options.author,
        creator="Poem Library Manager",
    )

    def draw_number(canvas, page_document) -> None:
        if options.page_numbers:
            canvas.setFont(_FONT, _PAGE_NUMBER_SIZE)
            canvas.drawCentredString(
                width / 2, max(bottom / 2 - _PAGE_NUMBER_SIZE / 3, _PAGE_NUMBER_MINIMUM_BASE), str(page_document.page)
            )

    document.addPageTemplates(
        [
            PageTemplate(
                id="book",
                frames=[
                    Frame(
                        left,
                        bottom,
                        width - left - right,
                        height - top - bottom,
                        leftPadding=0,
                        rightPadding=0,
                        topPadding=0,
                        bottomPadding=0,
                    )
                ],
                onPage=draw_number,
            )
        ]
    )
    story, has_contents = _story(poems, title, options, _styles(book_size(poems), options))
    document.multiBuild(story) if has_contents else document.build(story)
    return document.page


def page_count(poems: list[PoemDocument], title: str, options: ExportOptions) -> int:
    """How many pages the book takes with these options."""
    return build_book(BytesIO(), poems, title, options)


def export_pdf(poems: list[PoemDocument], title: str, target: Path, options: ExportOptions) -> None:
    """Write the PDF."""
    build_book(str(target), poems, title, options)
