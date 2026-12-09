"""The paper of a poem sheet: pages one under another with a gap between them, the title on the first."""

from PyQt6.QtCore import QRect
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import QFrame, QLineEdit

from themes.theme import theme_manager
from ui.library.sheet.sheet_text import SheetTextEdit

PAGE_GAP = 24


class SheetPaper(QFrame):
    """Holds the title and the text; paints a page for every page of the text. The first page is taller by the title."""

    def __init__(self, title_edit: QLineEdit, body_edit: SheetTextEdit):
        super().__init__()
        self.setObjectName("sheetPaper")
        self._title_edit = title_edit
        self._body_edit = body_edit
        self._page_width = 0
        self._page_height = 0
        self._margins = (0, 0, 0, 0)  # left, top, right, bottom
        self._title_height = 0
        body_edit.setParent(self)
        title_edit.setParent(self)
        theme_manager.theme_changed.connect(self.update)

    def set_page(self, width: int, height: int, margins: tuple[int, int, int, int]) -> None:
        """Set the page size and margins in pixels; call arrange afterwards."""
        self._page_width, self._page_height, self._margins = width, height, margins
        self._body_edit.set_page_layout(height, PAGE_GAP, margins)

    def arrange(self) -> None:
        """Place the title and the text and make the paper as tall as its pages."""
        left, top, right, _ = self._margins
        self._title_height = self._title_edit.sizeHint().height() if self._title_edit.isVisibleTo(self) else 0
        cell = self._page_height + PAGE_GAP
        pages = self._body_edit.page_count
        self._title_edit.setGeometry(left, top, self._page_width - left - right, self._title_height)
        self._body_edit.setGeometry(0, self._title_height, self._page_width, pages * cell)
        self.setFixedSize(self._page_width, self._title_height + pages * cell - PAGE_GAP)
        self.update()

    def paintEvent(self, event):
        """Draw the pages; the gaps between them stay clear."""
        tokens = theme_manager.tokens
        painter = QPainter(self)
        painter.setBrush(QColor(tokens["paper_bg"]))
        painter.setPen(QColor(tokens["paper_border"]))
        cell = self._page_height + PAGE_GAP
        for number in range(self._body_edit.page_count):
            top = 0 if number == 0 else self._title_height + number * cell
            height = self._page_height + (self._title_height if number == 0 else 0)
            painter.drawRect(QRect(0, top, self._page_width - 1, height - 1))
