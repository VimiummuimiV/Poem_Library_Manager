"""The layout of the text of a sheet: the lines stand on pages exactly where Word puts them in the saved file."""

from bisect import bisect_right
from functools import lru_cache

from PyQt6.QtCore import QPointF, QRectF, QSizeF, Qt
from PyQt6.QtGui import (
    QAbstractTextDocumentLayout,
    QFont,
    QFontMetricsF,
    QPainter,
    QPalette,
    QTextBlock,
    QTextDocument,
    QTextLayout,
    QTextLine,
    QTextOption,
)

from core.pagination import Block, line_advance, paginate
from core.storage.docx_layout import PrintParagraph, SheetRules

_PIXELS_PER_POINT = 96 / 72
_MEASURE_SCALE = 20  # pixels to the point, as in the printed pages
_TAB_PIXELS = 48  # the default tab stop of Word
_CURSOR_WIDTH = 1
_PREEDIT_CURSOR = -2  # Qt codes the cursor inside the text of an input method from here down


@lru_cache(maxsize=256)
def _font_height(family: str, points: float, bold: bool, italic: bool) -> float:
    """Height of a font in points, measured at 20 pixels to the point as the printed pages do (no rounding to pixels)."""
    font = QFont()
    font.setFamilies([family])
    font.setPixelSize(max(1, round(points * _MEASURE_SCALE)))
    font.setBold(bold)
    font.setItalic(italic)
    metrics = QFontMetricsF(font)
    return (metrics.ascent() + metrics.descent() + max(metrics.leading(), 0)) / _MEASURE_SCALE


def _natural_height(block: QTextBlock, line: QTextLine) -> float:
    """The tallest font of the line, in points."""
    start, end = line.textStart(), line.textStart() + line.textLength()
    tallest = 0.0
    for span in block.layout().formats() or ():
        if span.start < end and span.start + span.length > start:
            tallest = max(tallest, _format_height(span.format.font()))
    iterator = block.begin()
    while not iterator.atEnd():
        fragment = iterator.fragment()
        place = fragment.position() - block.position()
        if place < end and place + fragment.length() > start:
            tallest = max(tallest, _format_height(fragment.charFormat().font()))
        iterator += 1
    return tallest or _format_height(block.document().defaultFont())


def _format_height(font: QFont) -> float:
    points = font.pointSizeF() if font.pointSizeF() > 0 else font.pixelSize() / _PIXELS_PER_POINT
    return _font_height(font.family(), points, font.bold(), font.italic())


def _measured(paragraph: PrintParagraph, block: QTextBlock, line: QTextLine) -> tuple[float, float]:
    """Glyph height and distance to the next line, in points."""
    natural = _natural_height(block, line)
    return natural, line_advance(paragraph.line_rule, paragraph.line, natural)


def _break_lines(layout: QTextLayout, width: float, alignment: Qt.AlignmentFlag) -> None:
    option = QTextOption(alignment)
    option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
    option.setTabStopDistance(_TAB_PIXELS)
    option.setUseDesignMetrics(True)  # the widths do not depend on the screen, as those of Word
    layout.setTextOption(option)
    layout.beginLayout()
    while True:
        line = layout.createLine()
        if not line.isValid():
            break
        line.setLineWidth(width)
    layout.endLayout()


class PagedTextLayout(QAbstractTextDocumentLayout):
    """Places the blocks of a poem on pages by the rules of its DOCX file; the title takes its room on the first."""

    def __init__(self, document: QTextDocument):
        super().__init__(document)
        self._rules: SheetRules | None = None  # until the page is set, nothing is laid out
        self._cell_height = 0  # a page and the gap under it, in pixels
        self._title: tuple[str, QFont] | None = None
        self._title_rect = QRectF()
        self._bottoms: list[float] = []  # of every block, for painting and hit tests
        self._pages = 1

    @property
    def title_rect(self) -> QRectF:
        """Where the title stands on the first page; empty without a title."""
        return self._title_rect

    @property
    def _text_left(self) -> float:
        return self._rules.page.left * _PIXELS_PER_POINT

    @property
    def _text_width(self) -> float:
        page = self._rules.page
        return (page.width - page.left - page.right) * _PIXELS_PER_POINT

    def set_page(self, rules: SheetRules, cell_height: int) -> None:
        """Lay everything out on the pages of the rules, a page and its gap being cell_height pixels."""
        self._rules, self._cell_height = rules, cell_height
        block = self.document().begin()
        while block.isValid():
            self._break_block(block)
            block = block.next()
        self._place()

    def set_title(self, title: tuple[str, QFont] | None) -> None:
        """Reserve the room of a title over the text, None for none."""
        if title != self._title:
            self._title = title
            self._place()

    def documentChanged(self, position: int, removed: int, added: int) -> None:
        """Break the lines of the changed blocks again and place all blocks."""
        if self._rules is None:
            return
        block = self.document().findBlock(position)
        while block.isValid() and block.position() <= position + added:
            self._break_block(block)
            block = block.next()
        self._place()

    def _break_block(self, block: QTextBlock) -> None:
        _break_lines(block.layout(), self._text_width, block.blockFormat().alignment())

    def _title_block(self) -> Block:
        paragraph = self._rules.title
        text, font = self._title
        layout = QTextLayout(text, font)
        _break_lines(layout, self._text_width, Qt.AlignmentFlag.AlignLeft)
        natural = _format_height(font)
        advance = line_advance(paragraph.line_rule, paragraph.line, natural)
        lines = ((natural, advance),) * layout.lineCount()
        return Block(lines, space_before=paragraph.space_before, space_after=paragraph.space_after, keep_next=True)

    def _text_blocks(self) -> list[Block]:
        """One block of the pagination per line of the document: a stanza is one paragraph that stays together."""
        rules = self._rules
        found = []
        block = self.document().begin()
        previous_text = False
        while block.isValid():
            if block.layout().lineCount() == 0:
                self._break_block(block)
            layout = block.layout()
            following = block.next()
            has_text = bool(block.text())
            paragraph = rules.text if has_text else rules.blank
            lines = tuple(_measured(paragraph, block, layout.lineAt(number)) for number in range(layout.lineCount()))
            if has_text:
                joined = (
                    following.isValid()
                    and bool(following.text())
                    and following.blockFormat().alignment() == block.blockFormat().alignment()
                )
                gap = rules.stanza_gap if following.isValid() and not following.text() else 0.0
                found.append(Block(lines, space_after=gap, keep_together=True, keep_next=joined))
            elif previous_text:  # the first empty line is the space after the stanza, not a line of its own
                found.append(Block(((0.0, 0.0),)))
            else:
                found.append(Block(lines, space_before=paragraph.space_before, space_after=paragraph.space_after))
            previous_text = has_text
            block = following
        return found

    def _place(self) -> None:
        if self._rules is None:
            return
        page = self._rules.page
        title = [self._title_block()] if self._title else []
        blocks = title + self._text_blocks()
        pages = paginate(blocks, page.height - page.top - page.bottom)
        self._title_rect = QRectF()
        self._bottoms = [0.0] * (len(blocks) - len(title))
        for page_number, pieces in enumerate(pages):
            upper = page_number * self._cell_height + page.top * _PIXELS_PER_POINT
            for piece in pieces:
                top = upper + piece.top * _PIXELS_PER_POINT
                advances = [advance * _PIXELS_PER_POINT for _, advance in blocks[piece.block].lines]
                if piece.block < len(title):
                    height = sum(advances[piece.start:piece.end])
                    self._title_rect = QRectF(self._text_left, top, self._text_width, height)
                    continue
                number = piece.block - len(title)
                layout = self.document().findBlockByNumber(number).layout()
                if piece.start == 0:
                    layout.setPosition(QPointF(self._text_left, top))
                for index in range(piece.start, piece.end):
                    layout.lineAt(index).setPosition(QPointF(0, top - layout.position().y()))
                    top += advances[index]
                self._bottoms[number] = top
        resized = len(pages) != self._pages
        self._pages = len(pages)
        if resized:
            self.documentSizeChanged.emit(self.documentSize())
        self.update.emit(QRectF(QPointF(), self.documentSize()))

    def pageCount(self) -> int:
        """How many pages the text takes."""
        return self._pages

    def documentSize(self) -> QSizeF:
        """All pages with the gaps under them."""
        if self._rules is None:
            return QSizeF()
        return QSizeF(self._rules.page.width * _PIXELS_PER_POINT, self._pages * self._cell_height)

    def frameBoundingRect(self, frame) -> QRectF:
        """The whole document; a poem has no frames."""
        return QRectF(QPointF(), self.documentSize())

    def blockBoundingRect(self, block: QTextBlock) -> QRectF:
        """Where the block stands, its line spacing included."""
        number = block.blockNumber()
        if not block.isValid() or number >= len(self._bottoms):
            return QRectF()
        position = block.layout().position()
        return QRectF(position.x(), position.y(), self._text_width, self._bottoms[number] - position.y())

    def hitTest(self, point: QPointF, accuracy: Qt.HitTestAccuracy) -> int:
        """The place of the text at a point; -1 for an exact test outside the text."""
        exact = accuracy == Qt.HitTestAccuracy.ExactHit
        if not self._bottoms:
            return -1 if exact else 0
        number = min(bisect_right(self._bottoms, point.y()), len(self._bottoms) - 1)
        block = self.document().findBlockByNumber(number)
        layout = block.layout()
        local = point - layout.position()
        line = layout.lineAt(0)
        for index in range(1, layout.lineCount()):
            if layout.lineAt(index).y() > local.y():
                break
            line = layout.lineAt(index)
        if exact and not (line.y() <= local.y() <= line.y() + line.height() and line.naturalTextRect().contains(local)):
            return -1
        return block.position() + line.xToCursor(local.x())

    def draw(self, painter: QPainter, context: QAbstractTextDocumentLayout.PaintContext) -> None:
        """Draw the blocks that meet the clip, their selections and the cursor."""
        if not self._bottoms:
            return
        painter.setPen(context.palette.color(QPalette.ColorRole.Text))
        clip = context.clip
        first = bisect_right(self._bottoms, clip.top()) if clip.isValid() else 0
        block = self.document().findBlockByNumber(first)
        while block.isValid():
            layout = block.layout()
            if clip.isValid() and layout.position().y() > clip.bottom():
                break
            start, length = block.position(), block.length()
            ranges = []
            for selection in context.selections:
                first_place = max(selection.cursor.selectionStart() - start, 0)
                end_place = min(selection.cursor.selectionEnd() - start, length)
                if end_place > first_place:
                    span = QTextLayout.FormatRange()
                    span.start, span.length, span.format = first_place, end_place - first_place, selection.format
                    ranges.append(span)
            layout.draw(painter, QPointF(), ranges, clip)
            cursor = context.cursorPosition
            if start <= cursor < start + length:
                layout.drawCursor(painter, QPointF(), cursor - start, _CURSOR_WIDTH)
            elif cursor <= _PREEDIT_CURSOR and layout.preeditAreaText():
                inside = layout.preeditAreaPosition() - (cursor - _PREEDIT_CURSOR)
                layout.drawCursor(painter, QPointF(), inside, _CURSOR_WIDTH)
            block = block.next()
