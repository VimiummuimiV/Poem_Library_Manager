"""The pages of a print as they will come out: white sheets with black text on the desk, whatever the theme."""

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QColor, QPainter, QPen
from PyQt6.QtWidgets import QGraphicsItem

from components.zoom_desk import DEFAULT_ZOOM, ZoomDesk
from helpers.fonts import UNITS_PER_POINT
from themes.theme import theme_manager
from ui.dialogs.print_pages import PrintPages

_PIXELS_PER_POINT = 96 / 72
_MINIMUM_ZOOM = 20  # lower than for sheets: many pages can be seen at once
_PAPER = "#ffffff"


class _Page(QGraphicsItem):
    """One page of the print, painted only while it is in view."""

    def __init__(self, pages: PrintPages, index: int):
        super().__init__()
        self._pages = pages
        self._index = index
        width, height = pages.page_size(index)
        self._rect = QRectF(0, 0, width * _PIXELS_PER_POINT, height * _PIXELS_PER_POINT)

    def boundingRect(self) -> QRectF:
        """The paper in pixels at 100%."""
        return self._rect

    def paint(self, painter: QPainter, option, widget=None):
        """Draw the paper and its text."""
        painter.setPen(QPen(QColor(theme_manager.tokens["paper_border"]), 0))
        painter.setBrush(QColor(_PAPER))
        painter.drawRect(self._rect)
        painter.save()
        painter.setClipRect(self._rect)
        painter.scale(_PIXELS_PER_POINT / UNITS_PER_POINT, _PIXELS_PER_POINT / UNITS_PER_POINT)
        self._pages.paint(painter, self._index)
        painter.restore()


class PrintPreview(ZoomDesk):
    """Pages in rows as many as fit; the view fits the width when it opens and until another zoom is chosen."""

    def __init__(self, pages: PrintPages):
        super().__init__(minimum_zoom=_MINIMUM_ZOOM)
        self.zoom_layout.insertStretch(0)  # the zoom panel stands at the right, as under a desk of sheets
        # a bar that comes and goes would change the width that was just fitted
        self.view.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self._items = [_Page(pages, index) for index in range(len(pages))]
        for item in self._items:
            self.scene.addItem(item)
        self._is_fitted = True
        self.zoom_changed.connect(self._unfit)
        theme_manager.theme_changed.connect(self.scene.update)
        self.start_zoom(DEFAULT_ZOOM)
        self._is_fitted = True

    def page_width(self) -> float:
        """The widest page."""
        return max(item.boundingRect().width() for item in self._items)

    def placed_items(self) -> list[tuple[QGraphicsItem, float, float]]:
        """The pages with their sizes."""
        return [(item, item.boundingRect().width(), item.boundingRect().height()) for item in self._items]

    def fit_width(self) -> None:
        """One page in a row, as wide as the view, also after a resize."""
        super().fit_width()
        self._is_fitted = True

    def on_viewport_resized(self) -> None:
        """Keep the width fitted or refill the rows; a view at the first page stays there, as when it opens."""
        vertical = self.scroll_bars()[1]
        is_at_top = vertical.value() == vertical.minimum()
        if self._is_fitted:
            self.fit_width()
        super().on_viewport_resized()
        if is_at_top:
            vertical.setValue(vertical.minimum())

    def _unfit(self) -> None:
        self._is_fitted = False
