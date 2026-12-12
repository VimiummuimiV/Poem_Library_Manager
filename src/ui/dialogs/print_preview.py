"""The pages of a print as they will come out: white sheets with black text on the desk, whatever the theme."""

from PyQt6.QtCore import QRectF, pyqtSignal
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import QScrollArea, QWidget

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
    """Paints the pages one under another; only those in view."""

    def __init__(self, pages: PrintPages):
        super().__init__()
        self._pages = pages
        self._zoom = 1.0
        self._sizes = [pages.page_size(index) for index in range(len(pages))]
        theme_manager.theme_changed.connect(self.update)

    @property
    def widest(self) -> float:
        """The widest page in points."""
        return max(width for width, _ in self._sizes)

    def set_zoom(self, zoom: float) -> None:
        """Resize the sheet to the zoom (1 is 96 pixels to the inch)."""
        self._zoom = zoom
        scale = zoom * _PIXELS_PER_POINT
        height = sum(h * scale for _, h in self._sizes) + _GAP * (len(self._sizes) - 1) + 2 * _MARGIN
        self.setFixedSize(round(self.widest * scale + 2 * _MARGIN), round(height))
        self.update()

    def paintEvent(self, event):
        """Draw the pages that meet the dirty rectangle."""
        tokens = theme_manager.tokens
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        painter.fillRect(event.rect(), QColor(tokens["desk_bg"]))
        scale = self._zoom * _PIXELS_PER_POINT
        top = float(_MARGIN)
        for index, (width, height) in enumerate(self._sizes):
            page = QRectF((self.width() - width * scale) / 2, top, width * scale, height * scale)
            top += page.height() + _GAP
            if not page.intersects(QRectF(event.rect())):
                continue
            painter.setPen(QColor(tokens["paper_border"]))
            painter.setBrush(QColor(_PAPER))
            painter.drawRect(page.adjusted(0, 0, -1, -1))
            painter.save()
            painter.setClipRect(page)
            painter.translate(page.topLeft())
            painter.scale(scale / UNITS_PER_POINT, scale / UNITS_PER_POINT)
            self._pages.paint(painter, index)
            painter.restore()


class PrintPreview(QScrollArea):
    """Scrolling pages with a zoom; the view fits the width when it opens."""

    zoom_changed = pyqtSignal()

    def __init__(self, pages: PrintPages):
        super().__init__()
        self.setObjectName("sheetDesk")
        self._body = _Pages(pages)
        self.setWidget(self._body)
        self._fit = True
        self._zoom = 1.0

    def step_zoom(self, direction: int) -> None:
        """Zoom in (1) or out (-1) by one step."""
        self._set_zoom(self._zoom * (_ZOOM_STEP if direction > 0 else 1 / _ZOOM_STEP), fit=False)

    def fit_width(self) -> None:
        """Make the widest page as wide as the view."""
        self._set_zoom(self._width_zoom(), fit=True)

    def _width_zoom(self) -> float:
        room = self.viewport().width() - 2 * _MARGIN
        return room / (self._body.widest * _PIXELS_PER_POINT)

    def _set_zoom(self, zoom: float, fit: bool) -> None:
        self._fit = fit
        self._zoom = min(max(zoom, _MIN_ZOOM), _MAX_ZOOM)
        self._body.set_zoom(self._zoom)
        self.zoom_changed.emit()

    def resizeEvent(self, event):
        """Keep the width fitted while the user has not zoomed."""
        super().resizeEvent(event)
        if self._fit:
            self._set_zoom(self._width_zoom(), fit=True)
