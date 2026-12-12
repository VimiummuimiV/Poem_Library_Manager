"""The pages of a print as they will come out: white sheets with black text on the desk, whatever the theme."""

from PyQt6.QtCore import QRectF, QSize, pyqtSignal
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import QScrollArea, QWidget

from components.auto_scroll import AutoScroller
from helpers.fonts import UNITS_PER_POINT
from themes.theme import theme_manager
from ui.dialogs.print_pages import PrintPages

_PIXELS_PER_POINT = 96 / 72
_GAP = 24
_MARGIN = 24
_MIN_ZOOM = 0.2
_MAX_ZOOM = 5.0
_ZOOM_STEP = 1.2
_PAPER = "#ffffff"


class _Pages(QWidget):
    """Paints the pages in a grid, as many in a row as the view holds; only those in view."""

    def __init__(self, pages: PrintPages):
        super().__init__()
        self._pages = pages
        self._scale = _PIXELS_PER_POINT
        self._sizes = [pages.page_size(index) for index in range(len(pages))]
        self._rects: list[QRectF] = []
        theme_manager.theme_changed.connect(self.update)

    @property
    def _widest(self) -> float:
        """The widest page in points."""
        return max(width for width, _ in self._sizes)

    def _columns_for(self, zoom: float, room: float) -> int:
        """How many pages of the zoom stand side by side in the room (pixels)."""
        cell = self._widest * zoom * _PIXELS_PER_POINT
        return max(1, min(len(self._sizes), int((room + _GAP) // (cell + _GAP))))

    def _set_layout(self, zoom: float, columns: int, view_size: QSize) -> None:
        """Place the pages at the zoom (1 is 96 pixels to the inch) in rows of `columns`, centered in the view (the desk fills it)."""
        self._scale = zoom * _PIXELS_PER_POINT
        cell = self._widest * self._scale
        grid = columns * cell + (columns - 1) * _GAP
        width = max(view_size.width(), round(grid + 2 * _MARGIN))
        left = (width - grid) / 2
        self._rects = []
        top = float(_MARGIN)
        for start in range(0, len(self._sizes), columns):
            row = self._sizes[start:start + columns]
            for column, (page_width, page_height) in enumerate(row):
                x = left + column * (cell + _GAP) + (cell - page_width * self._scale) / 2
                self._rects.append(QRectF(x, top, page_width * self._scale, page_height * self._scale))
            top += max(h for _, h in row) * self._scale + _GAP
        self.setFixedSize(width, max(view_size.height(), round(top - _GAP + _MARGIN)))
        self.update()

    def paintEvent(self, event):
        """Draw the pages that meet the dirty rectangle."""
        tokens = theme_manager.tokens
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        painter.fillRect(event.rect(), QColor(tokens["desk_bg"]))
        dirty = QRectF(event.rect())
        for index, page in enumerate(self._rects):
            if not page.intersects(dirty):
                continue
            painter.setPen(QColor(tokens["paper_border"]))
            painter.setBrush(QColor(_PAPER))
            painter.drawRect(page.adjusted(0, 0, -1, -1))
            painter.save()
            painter.setClipRect(page)
            painter.translate(page.topLeft())
            painter.scale(self._scale / UNITS_PER_POINT, self._scale / UNITS_PER_POINT)
            self._pages.paint(painter, index)
            painter.restore()


class PrintPreview(QScrollArea):
    """Scrolling pages with a zoom; the view fits the width when it opens, zoomed out it fills rows like a grid."""

    zoom_changed = pyqtSignal()

    def __init__(self, pages: PrintPages):
        super().__init__()
        self.setObjectName("sheetDesk")
        self._body = _Pages(pages)
        self.setWidget(self._body)
        self._auto_scroller = AutoScroller(self)
        self._fit = True
        self._zoom = 1.0

    def step_zoom(self, direction: int) -> None:
        """Zoom in (1) or out (-1) by one step."""
        self._set_zoom(self._zoom * (_ZOOM_STEP if direction > 0 else 1 / _ZOOM_STEP), fit=False)

    def fit_width(self) -> None:
        """Make the widest page as wide as the view: one page in a row again."""
        self._set_zoom(self._width_zoom(), fit=True)

    def _room(self) -> int:
        return self.viewport().width() - 2 * _MARGIN

    def _width_zoom(self) -> float:
        return self._room() / (self._body._widest * _PIXELS_PER_POINT)

    def _set_zoom(self, zoom: float, fit: bool) -> None:
        self._fit = fit
        self._zoom = min(max(zoom, _MIN_ZOOM), _MAX_ZOOM)
        self._arrange()
        self.zoom_changed.emit()

    def _arrange(self) -> None:
        columns = 1 if self._fit else self._body._columns_for(self._zoom, self._room())
        self._body._set_layout(self._zoom, columns, self.viewport().size())

    def resizeEvent(self, event):
        """Refit the width, or refill the rows, when the view changes size."""
        super().resizeEvent(event)
        if self._fit:
            self._set_zoom(self._width_zoom(), fit=True)
        else:
            self._arrange()
