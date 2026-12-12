"""The pages of print documents: lines measured by Qt, broken into pages as Word does, drawn by a painter."""

from PyQt6.QtCore import QLineF, QPointF, Qt
from PyQt6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QPainter,
    QPen,
    QTextCharFormat,
    QTextLayout,
    QTextLine,
    QTextOption,
)

from core.pagination import Block, line_advance, paginate
from core.storage.docx_layout import PrintDocument, PrintParagraph, PrintRun

# the text is laid out in twentieths of a point (twips): pixel fonts of that size measure the same on every device
UNITS_PER_POINT = 20
_TAB_POINTS = 36  # the default tab stop of Word
_UNBOUNDED_WIDTH = 1_000_000
_TEXT_COLOR = "#000000"
_ALIGNMENT_FLAGS = {
    "": Qt.AlignmentFlag.AlignLeft,
    "center": Qt.AlignmentFlag.AlignHCenter,
    "right": Qt.AlignmentFlag.AlignRight,
    "justify": Qt.AlignmentFlag.AlignJustify,
}


def _font(run: PrintRun) -> QFont:
    font = QFont()
    font.setFamilies([run.family])
    font.setPixelSize(max(1, round(run.size * UNITS_PER_POINT)))
    font.setBold(run.bold)
    font.setItalic(run.italic)
    font.setUnderline(run.underline)
    font.setStrikeOut(run.strike)
    font.setKerning(run.kerning)
    font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    if run.letter_spacing:
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, run.letter_spacing * UNITS_PER_POINT)
    return font


def _height(metrics: QFontMetricsF) -> float:
    return metrics.ascent() + metrics.descent() + max(metrics.leading(), 0)


def _format(run: PrintRun) -> QTextCharFormat:
    text_format = QTextCharFormat()
    text_format.setFont(_font(run))
    if run.color:
        text_format.setForeground(QColor(run.color))
    if run.highlight:
        text_format.setBackground(QColor(run.highlight))
    return text_format


class _LaidParagraph:
    """The Qt layout of one paragraph and the block it makes for the pagination."""

    def __init__(self, paragraph: PrintParagraph, text_width: float):
        self.paragraph = paragraph
        self.width = text_width - paragraph.left_indent - paragraph.right_indent
        text = "".join(run.text for run in paragraph.runs)
        first = paragraph.runs[0] if paragraph.runs else paragraph.mark
        self.layout = QTextLayout(text, _font(first))
        option = QTextOption(_ALIGNMENT_FLAGS[paragraph.alignment])
        option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        option.setTabStopDistance(_TAB_POINTS * UNITS_PER_POINT)
        option.setUseDesignMetrics(True)
        self.layout.setTextOption(option)
        formats, start = [], 0
        for run in paragraph.runs:
            span = QTextLayout.FormatRange()
            span.start, span.length, span.format = start, len(run.text.encode("utf-16-le")) // 2, _format(run)
            formats.append(span)
            start += span.length
        self.layout.setFormats(formats)
        # where each run stands and how tall its font is
        self._spans = [
            (span.start, span.start + span.length, _height(QFontMetricsF(span.format.font()))) for span in formats
        ]
        self.lines: list[QTextLine] = []
        self._break_lines()
        self.block = Block(
            self._heights(),
            space_before=paragraph.space_before,
            space_after=paragraph.space_after,
            keep_together=paragraph.keep_together,
            keep_next=paragraph.keep_next,
            widow_control=paragraph.widow_control,
            break_before=paragraph.break_before,
            joined_style=paragraph.joined_style,
        )

    def _break_lines(self) -> None:
        self.layout.beginLayout()
        while True:
            line = self.layout.createLine()
            if not line.isValid():
                break
            indent = 0.0 if self.lines else self.paragraph.first_indent
            line.setLineWidth(max(1.0, self.width - indent) * UNITS_PER_POINT)
            line.setPosition(QPointF(indent * UNITS_PER_POINT, 0))
            self.lines.append(line)
        self.layout.endLayout()

    def _line_height(self, line: QTextLine) -> float:
        """The tallest font of the line; Word counts the space it wraps at too, which Qt leaves out."""
        start, end = line.textStart(), line.textStart() + line.textLength()
        tallest = max((height for first, last, height in self._spans if first < end and last > start), default=0.0)
        return max(tallest, line.ascent() + line.descent() + max(line.leading(), 0))

    def _heights(self) -> tuple[tuple[float, float], ...]:
        if self.layout.text():
            naturals = [self._line_height(line) for line in self.lines]
        else:
            naturals = [_height(QFontMetricsF(_font(self.paragraph.mark)))]
        heights = [
            (points, line_advance(self.paragraph.line_rule, self.paragraph.line, points))
            for points in (natural / UNITS_PER_POINT for natural in naturals)
        ]
        if self.paragraph.border_width:
            natural, advance = heights[-1]
            border = self.paragraph.border_space + self.paragraph.border_width
            heights[-1] = (natural + border, advance + border)
        return tuple(heights)

    def paint(self, painter: QPainter, left: float, top: float, start: int, end: int) -> None:
        """Draw the lines of one page, the first of them at the given point of the page (in points)."""
        x = (left + self.paragraph.left_indent) * UNITS_PER_POINT
        y = top * UNITS_PER_POINT
        for number in range(start, end):
            advance = self.block.lines[number][1] * UNITS_PER_POINT
            if number < len(self.lines):
                line = self.lines[number]
                line.draw(painter, QPointF(x, y - line.y()))
            y += advance
        if self.paragraph.border_width and end == len(self.block.lines):
            width = self.paragraph.border_width * UNITS_PER_POINT
            rule = y - width / 2
            painter.save()
            painter.setPen(QPen(QColor(self.paragraph.border_color or _TEXT_COLOR), width))
            painter.drawLine(QLineF(x, rule, x + self.width * UNITS_PER_POINT, rule))
            painter.restore()


class PrintPages:
    """All pages of the documents; each document starts on a new page, as the file it is."""

    def __init__(self, documents: list[PrintDocument]):
        self._pages = []
        for document in documents:
            page = document.page
            laid = [_LaidParagraph(paragraph, page.width - page.left - page.right) for paragraph in document.paragraphs]
            pieces = paginate([paragraph.block for paragraph in laid], page.height - page.top - page.bottom)
            self._pages.extend((page, laid, page_pieces) for page_pieces in pieces)

    def __len__(self) -> int:
        return len(self._pages)

    def page_size(self, index: int) -> tuple[float, float]:
        """Width and height of a page in points."""
        page = self._pages[index][0]
        return page.width, page.height

    def lines_of(self, index: int) -> list[tuple[float, str]]:
        """The top (from the upper edge of the paper, in points) and the text of every line of a page."""
        page, laid, pieces = self._pages[index]
        result = []
        for piece in pieces:
            paragraph, top = laid[piece.block], page.top + piece.top
            for number in range(piece.start, piece.end):
                line = paragraph.lines[number]
                text = paragraph.layout.text()[line.textStart():line.textStart() + line.textLength()]
                result.append((top, text.strip()))
                top += paragraph.block.lines[number][1]
        return result

    def paint(self, painter: QPainter, index: int) -> None:
        """Draw one page on a painter whose units are UNITS_PER_POINT of the paper, from its corner."""
        page, laid, pieces = self._pages[index]
        painter.setPen(QColor(_TEXT_COLOR))
        for piece in pieces:
            laid[piece.block].paint(painter, page.left, page.top + piece.top, piece.start, piece.end)
