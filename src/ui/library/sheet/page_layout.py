"""The layout of the text of a sheet: the lines stand on pages exactly where Word puts them in the saved file."""

from dataclasses import dataclass

from PyQt6.QtCore import QPoint, QPointF, QRectF, QSizeF, Qt, pyqtSignal
from PyQt6.QtGui import (
    QAbstractTextDocumentLayout,
    QFont,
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
from helpers.fonts import font_height
from ui.library.rich_text import allows_split, starts_page

_PIXELS_PER_POINT = 96 / 72
_TAB_PIXELS = 48  # the default tab stop of Word
_CURSOR_WIDTH = 1
_PREEDIT_CURSOR = -2  # Qt codes the cursor inside the text of an input method from here down
BREAK = "break"  # a page the writer started
MOVED = "moved"  # a stanza that went to the next page whole
SPLIT = "split"  # a stanza torn between two pages


@dataclass(frozen=True)
class Transfer:
    """A page that does not start where plain flowing would start it, with the top left corner of its text."""

    page: int
    kind: str
    block_number: int  # the line whose flag the marker of the page changes
    x: int
    y: int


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
    return font_height(font.family(), points, font.bold(), font.italic())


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

    transfers_changed = pyqtSignal()

    def __init__(self, document: QTextDocument):
        super().__init__(document)
        self._rules: SheetRules | None = None  # until the page is set, nothing is laid out
        self._cell_width = 0  # a page and the gap beside it, in pixels
        self._cell_height = 0  # a page and the gap under it, in pixels
        self._columns = 1  # pages in a row; the pages fill a row, then the next one, as in Word's pages view
        self._title: tuple[str, QFont] | None = None
        self._title_rect = QRectF()
        self._bottoms: list[float] = []  # of every block
        self._page_pieces: list[list[tuple[int, int, int]]] = []  # per page: block number, first line, end line
        self._pages = 1
        self._size = QSizeF()
        self._transfers: list[Transfer] = []

    @property
    def title_rect(self) -> QRectF:
        """Where the title stands on the first page; empty without a title."""
        return self._title_rect

    @property
    def transfers(self) -> list[Transfer]:
        """The pages that start by a break of the writer or by the rule that keeps a stanza whole."""
        return self._transfers

    @property
    def _text_left(self) -> float:
        return self._rules.page.left * _PIXELS_PER_POINT

    @property
    def _text_width(self) -> float:
        page = self._rules.page
        return (page.width - page.left - page.right) * _PIXELS_PER_POINT

    def set_page(self, rules: SheetRules, cell_width: int, cell_height: int) -> None:
        """Lay everything out on the pages of the rules, a page and its gaps being cell_width by cell_height pixels."""
        self._rules, self._cell_width, self._cell_height = rules, cell_width, cell_height
        block = self.document().begin()
        while block.isValid():
            self._break_block(block)
            block = block.next()
        self._place()

    def set_columns(self, columns: int) -> None:
        """Put this many pages in a row."""
        if columns != self._columns:
            self._columns = columns
            self._place()

    def page_origin(self, number: int) -> QPoint:
        """The top left corner of a page."""
        row, column = divmod(number, self._columns)
        return QPoint(column * self._cell_width, row * self._cell_height)

    @property
    def grid(self) -> tuple[int, int]:
        """The columns and the rows the pages take."""
        columns = min(self._columns, self._pages)
        return columns, -(-self._pages // columns)

    def blocks_in(self, clip: QRectF) -> list[QTextBlock]:
        """The blocks that stand on the pages meeting the clip; all of them for an invalid clip."""
        if not self._page_pieces:
            return []
        if clip.isValid():
            first_row, last_row = max(int(clip.top() // self._cell_height), 0), int(clip.bottom() // self._cell_height)
            first_column = max(int(clip.left() // self._cell_width), 0)
            last_column = min(int(clip.right() // self._cell_width), self._columns - 1)
            pages = [
                row * self._columns + column
                for row in range(first_row, last_row + 1)
                for column in range(first_column, last_column + 1)
            ]
        else:
            pages = range(self._pages)
        numbers = {piece[0] for page in pages if page < self._pages for piece in self._page_pieces[page]}
        return [self.document().findBlockByNumber(number) for number in sorted(numbers)]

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

    def _text_blocks(self) -> tuple[list[Block], list[tuple[int, bool]]]:
        """One block of the pagination per line of the document: a stanza is a chain that stays together unless it may
        be torn. Also per line: where its stanza starts and whether it may be torn (-1 for an empty line).
        """
        rules = self._rules
        found = []
        stanzas = []
        block = self.document().begin()
        previous_text = False
        joined_before = False
        stanza_start, stanza_torn = 0, False
        while block.isValid():
            if block.layout().lineCount() == 0:
                self._break_block(block)
            layout = block.layout()
            following = block.next()
            block_format = block.blockFormat()
            page_break = starts_page(block_format)
            has_text = bool(block.text())
            paragraph = rules.text if has_text else rules.blank
            lines = tuple(_measured(paragraph, block, layout.lineAt(number)) for number in range(layout.lineCount()))
            if has_text:
                joined = (
                    following.isValid()
                    and bool(following.text())
                    and following.blockFormat().alignment() == block_format.alignment()
                )
                if not joined_before:
                    stanza_start, stanza_torn = block.blockNumber(), allows_split(block_format)
                gap = rules.stanza_gap if following.isValid() and not following.text() else 0.0
                found.append(
                    Block(
                        lines,
                        space_after=gap,
                        keep_together=not stanza_torn,
                        keep_next=joined and not stanza_torn,
                        break_before=page_break,
                    )
                )
                joined_before = joined
                stanzas.append((stanza_start, stanza_torn))
            else:
                if previous_text and not page_break:  # the first empty line is the space after the stanza, not a line
                    found.append(Block(((0.0, 0.0),)))
                else:
                    found.append(
                        Block(
                            lines,
                            space_before=paragraph.space_before,
                            space_after=paragraph.space_after,
                            break_before=page_break,
                        )
                    )
                joined_before = False
                stanzas.append((-1, False))
            previous_text = has_text
            block = following
        return found, stanzas

    def _transfers_of(
        self,
        pages: list[list],
        blocks: list[Block],
        stanzas: list[tuple[int, bool]],
        moved: set[int],
        title_blocks: int,
    ) -> list[Transfer]:
        """The pages whose first lines stand there by a flag of the writer or by the keeping of a stanza."""
        found = []
        for number, pieces in enumerate(pages):
            if number == 0 or not pieces:
                continue
            first = pieces[0]
            line_number = first.block - title_blocks
            if line_number < 0:
                continue
            stanza_start, torn = stanzas[line_number]
            if first.start == 0 and blocks[first.block].break_before:
                kind, target = BREAK, line_number
            elif first.start == 0 and first.block in moved:
                kind, target = MOVED, line_number
            elif torn and (first.start > 0 or stanza_start != line_number):
                kind, target = SPLIT, stanza_start
            else:
                continue
            origin = self.page_origin(number)
            top = origin.y() + self._rules.page.top * _PIXELS_PER_POINT
            found.append(Transfer(number, kind, target, origin.x() + round(self._text_left), round(top)))
        return found

    def _place(self) -> None:
        if self._rules is None:
            return
        page = self._rules.page
        title = [self._title_block()] if self._title else []
        text_blocks, stanzas = self._text_blocks()
        blocks = title + text_blocks
        moved: list[int] = []
        pages = paginate(blocks, page.height - page.top - page.bottom, moved)
        self._title_rect = QRectF()
        self._bottoms = [0.0] * (len(blocks) - len(title))
        self._page_pieces = [[] for _ in pages]
        for page_number, pieces in enumerate(pages):
            origin = self.page_origin(page_number)
            upper = origin.y() + page.top * _PIXELS_PER_POINT
            left = origin.x() + self._text_left
            for piece in pieces:
                top = upper + piece.top * _PIXELS_PER_POINT
                advances = [advance * _PIXELS_PER_POINT for _, advance in blocks[piece.block].lines]
                if piece.block < len(title):
                    height = sum(advances[piece.start:piece.end])
                    self._title_rect = QRectF(left, top, self._text_width, height)
                    continue
                number = piece.block - len(title)
                layout = self.document().findBlockByNumber(number).layout()
                if piece.start == 0:
                    layout.setPosition(QPointF(left, top))
                for index in range(piece.start, piece.end):
                    shift = QPointF(left, top) - layout.position()  # the lines stay where their page is
                    layout.lineAt(index).setPosition(shift)
                    top += advances[index]
                self._bottoms[number] = top
                self._page_pieces[page_number].append((number, piece.start, piece.end))
        self._pages = len(pages)
        transfers = self._transfers_of(pages, blocks, stanzas, set(moved), len(title))
        if transfers != self._transfers:
            self._transfers = transfers
            self.transfers_changed.emit()
        size = self.documentSize()
        if size != self._size:
            self._size = size
            self.documentSizeChanged.emit(size)
        self.update.emit(QRectF(QPointF(), self.documentSize()))

    def pageCount(self) -> int:
        """How many pages the text takes."""
        return self._pages

    def documentSize(self) -> QSizeF:
        """All pages with the gaps under them."""
        if self._rules is None:
            return QSizeF()
        columns, rows = self.grid
        width = (columns - 1) * self._cell_width + self._rules.page.width * _PIXELS_PER_POINT
        return QSizeF(width, rows * self._cell_height)

    def frameBoundingRect(self, frame) -> QRectF:
        """The whole document; a poem has no frames."""
        return QRectF(QPointF(), self.documentSize())

    def blockBoundingRect(self, block: QTextBlock) -> QRectF:
        """Where the block stands, its line spacing included."""
        number = block.blockNumber()
        if not block.isValid() or number >= len(self._bottoms):
            return QRectF()
        position = block.layout().position()
        return QRectF(position.x(), position.y(), self._text_width, max(self._bottoms[number] - position.y(), 0.0))

    def hitTest(self, point: QPointF, accuracy: Qt.HitTestAccuracy) -> int:
        """The place of the text at a point; -1 for an exact test outside the text."""
        exact = accuracy == Qt.HitTestAccuracy.ExactHit
        pieces = self._page_pieces[self._page_at(point)] if self._page_pieces else []
        if not pieces:
            return -1 if exact else 0
        piece = pieces[0]
        for candidate in pieces:  # the last piece that starts above the point
            layout = self.document().findBlockByNumber(candidate[0]).layout()
            if layout.position().y() + layout.lineAt(candidate[1]).y() > point.y():
                break
            piece = candidate
        number, first, end = piece
        block = self.document().findBlockByNumber(number)
        layout = block.layout()
        local = point - layout.position()
        line = layout.lineAt(first)
        for index in range(first + 1, end):
            if layout.lineAt(index).y() > local.y():
                break
            line = layout.lineAt(index)
        if exact and not (line.y() <= local.y() <= line.y() + line.height() and line.naturalTextRect().contains(local)):
            return -1
        return block.position() + line.xToCursor(local.x())

    def _page_at(self, point: QPointF) -> int:
        column = min(max(int(point.x() // self._cell_width), 0), self._columns - 1)
        return min(max(int(point.y() // self._cell_height), 0) * self._columns + column, self._pages - 1)

    def draw(self, painter: QPainter, context: QAbstractTextDocumentLayout.PaintContext) -> None:
        """Draw the blocks on the pages that meet the clip, their selections and the cursor."""
        painter.setPen(context.palette.color(QPalette.ColorRole.Text))
        clip = context.clip
        for block in self.blocks_in(clip):
            layout = block.layout()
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
