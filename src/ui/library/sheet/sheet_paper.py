"""The paper of a poem sheet: pages in rows of columns with a gap between them, the title on the first."""

from PyQt6.QtCore import QRect
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import QFrame, QLineEdit

from core.storage.docx_layout import SheetRules
from themes.theme import theme_manager
from ui.library.sheet.sheet_text import SheetTextEdit

PAGE_GAP = 24
_PIXELS_PER_POINT = 96 / 72


class SheetPaper(QFrame):
    """Holds the title and the text; paints a page for every page of the text. The title lies on the first one."""

    def __init__(self, title_edit: QLineEdit, body_edit: SheetTextEdit):
        super().__init__()
        self.setObjectName("sheetPaper")
        self._title_edit = title_edit
        self._body_edit = body_edit
        self._page_width = 0
        self._page_height = 0
        self._rules: SheetRules | None = None
        body_edit.setParent(self)
        title_edit.setParent(self)
        theme_manager.theme_changed.connect(self.update)

    def set_page(self, width: int, height: int, rules: SheetRules) -> None:
        """Set the page size in pixels and the layout rules; call arrange afterwards."""
        self._page_width, self._page_height, self._rules = width, height, rules
        self._body_edit.set_page_layout(rules, width + PAGE_GAP, height + PAGE_GAP)

    def set_columns(self, columns: int) -> None:
        """Put this many pages in a row; the paper follows through the size of the text."""
        self._body_edit.set_columns(columns)

    def arrange(self) -> None:
        """Place the title and the text and make the paper as tall as its pages."""
        shown = self._title_edit.isVisibleTo(self)
        has_title = shown and bool(self._title_edit.text())
        self._title_edit.ensurePolished()  # the stylesheet gives the title its size
        self._body_edit.set_title((self._title_edit.text(), self._title_edit.font()) if has_title else None)
        cell_width, cell_height = self._page_width + PAGE_GAP, self._page_height + PAGE_GAP
        columns, rows = self._body_edit.page_grid
        paper_width = (columns - 1) * cell_width + self._page_width
        self._body_edit.setGeometry(0, 0, paper_width, rows * cell_height)
        if has_title:
            area = self._body_edit.title_rect.toAlignedRect()
            # a longer title wraps in Word: its room is kept, the input shows it as one line
            height = min(area.height(), self._title_edit.sizeHint().height())
            self._title_edit.setGeometry(area.left(), area.top(), area.width(), height)
            self._title_edit.raise_()
        elif shown:
            # an empty title takes no room, as the file has no title: its input waits in the margin over the text
            page = self._rules.page
            height = self._title_edit.sizeHint().height()
            top = max(0, round(page.top * _PIXELS_PER_POINT) - height)
            width = round((page.width - page.left - page.right) * _PIXELS_PER_POINT)
            self._title_edit.setGeometry(round(page.left * _PIXELS_PER_POINT), top, width, height)
            self._title_edit.raise_()
        self.setFixedSize(paper_width, rows * cell_height - PAGE_GAP)
        self.update()

    def paintEvent(self, event):
        """Draw the pages; the gaps between them stay clear."""
        tokens = theme_manager.tokens
        painter = QPainter(self)
        painter.setBrush(QColor(tokens["paper_bg"]))
        painter.setPen(QColor(tokens["paper_border"]))
        for number in range(self._body_edit.page_count):
            origin = self._body_edit.page_origin(number)
            painter.drawRect(QRect(origin.x(), origin.y(), self._page_width - 1, self._page_height - 1))
