"""Dialog text zoom and window size that follows it, capped to a share of the screen."""

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import QDialog, QLabel, QTextBrowser, QWidget

from components.zoom_shortcuts import add_zoom_shortcuts
from core.state.ui_state import ui_state

_SCREEN_SHARE = 0.9
_DEFAULT_ZOOM = 100
_ZOOM_LIMITS = (70, 250)
_ZOOM_STEP = 10
_ZOOM_HINT = "Ctrl +, Ctrl −, Ctrl 0, Ctrl + колесо"


class ZoomableTextBrowser(QTextBrowser):
    """QTextBrowser that emits zoom_requested on Ctrl + wheel."""

    zoom_requested = pyqtSignal(int)

    def wheelEvent(self, event):
        """Ctrl + wheel changes the text size."""
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.zoom_requested.emit(1 if event.angleDelta().y() > 0 else -1)
            event.accept()
        else:
            super().wheelEvent(event)


class ScaledTextDialog(QDialog):
    """A dialog of text pages with a remembered text size; the window grows and shrinks with it.

    A subclass makes its pages with add_browser, puts them and zoom_label in a layout, then calls setup_zoom.
    """

    def __init__(self, zoom_key: str, size: tuple[int, int], minimum_height: int, parent: QWidget | None = None):
        super().__init__(parent)
        self._zoom_key = zoom_key
        self._base_size = size
        self._base_minimum_height = minimum_height
        self._zoom = ui_state.get(zoom_key, _DEFAULT_ZOOM)
        self._browsers: list[ZoomableTextBrowser] = []
        self.zoom_label = QLabel()
        self.zoom_label.setObjectName("mutedLabel")

    def add_browser(self, html: str) -> ZoomableTextBrowser:
        """Make a text page that follows the zoom."""
        browser = ZoomableTextBrowser()
        browser.setHtml(html)
        browser.zoom_requested.connect(self._step_zoom)
        self._browsers.append(browser)
        return browser

    def setup_zoom(self) -> None:
        """Wire the shortcuts and size the text and the window; call once the content is laid out."""
        add_zoom_shortcuts(self, self._step_zoom, self._reset_zoom)
        self._apply_zoom()
        self._fit_window()

    def minimum_content_width(self) -> int:
        """The width the window must not go below, for example that of a tab bar."""
        return 0

    def showEvent(self, event):
        """Apply the size again once the stylesheet has set the fonts."""
        super().showEvent(event)
        self._apply_zoom()

    def _step_zoom(self, direction: int) -> None:
        self._set_zoom(self._zoom + direction * _ZOOM_STEP)

    def _reset_zoom(self) -> None:
        self._set_zoom(_DEFAULT_ZOOM)

    def _set_zoom(self, percent: int) -> None:
        self._zoom = max(_ZOOM_LIMITS[0], min(_ZOOM_LIMITS[1], percent))
        ui_state.set(self._zoom_key, self._zoom)
        self._apply_zoom()
        self._fit_window()

    def _fit_window(self) -> None:
        """Size the window with the text, around its middle, within a share of the screen."""
        area = self.screen().availableGeometry()
        scale = self._zoom / 100
        width = max(int(self._base_size[0] * scale), self.minimum_content_width())
        height = max(int(self._base_size[1] * scale), self._base_minimum_height)
        center = self.frameGeometry().center()
        self.resize(min(width, int(area.width() * _SCREEN_SHARE)), min(height, int(area.height() * _SCREEN_SHARE)))
        if self.isVisible():
            frame = self.frameGeometry()
            frame.moveCenter(center)
            left = max(area.left(), min(frame.left(), area.right() + 1 - frame.width()))
            top = max(area.top(), min(frame.top(), area.bottom() + 1 - frame.height()))
            self.move(left, top)

    def _apply_zoom(self) -> None:
        font = QFont(self.font())
        font.setPointSizeF(self.font().pointSizeF() * self._zoom / 100)
        for browser in self._browsers:
            browser.document().setDefaultFont(font)
        self.zoom_label.setText(f"Размер текста: {self._zoom}%  ({_ZOOM_HINT})")
