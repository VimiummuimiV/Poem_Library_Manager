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


def fit_scaled_dialog(
    dialog: QWidget,
    base_width: int,
    base_height: int,
    zoom_percent: int,
    *,
    minimum_width: int = 0,
    minimum_height: int = 0,
    screen_share: float = _SCREEN_SHARE,
) -> None:
    """Size the dialog from the base size and zoom; keep it on the screen and under screen_share of the available area."""
    area = dialog.screen().availableGeometry()
    scale = zoom_percent / 100
    width = min(max(int(base_width * scale), minimum_width), int(area.width() * screen_share))
    height = min(max(int(base_height * scale), minimum_height), int(area.height() * screen_share))
    frame = dialog.frameGeometry()
    center = frame.center()
    dialog.resize(width, height)
    if dialog.isVisible():
        # grow and shrink around the middle, and stay on the screen
        frame = dialog.frameGeometry()
        frame.moveCenter(center)
        left = max(area.left(), min(frame.left(), area.right() + 1 - frame.width()))
        top = max(area.top(), min(frame.top(), area.bottom() + 1 - frame.height()))
        dialog.move(left, top)


class ScaledTextDialog(QDialog):
    """QDialog with remembered text zoom, shortcuts, and a window size that follows the zoom.

    Subclasses set _SIZE, _MINIMUM_HEIGHT, _ZOOM_KEY; implement _zoom_browsers() and may
    override _zoom_minimum_width(). Call _setup_zoom(label) after the layout is built.
    """

    _SIZE = (560, 420)
    _MINIMUM_HEIGHT = 280
    _ZOOM_KEY = "dialog_zoom"

    def _setup_zoom(self, label: QLabel) -> None:
        """Wire shortcuts, load the stored zoom and apply it. Call once the content is ready."""
        self._zoom_label = label
        self._zoom_label.setObjectName("mutedLabel")
        self._zoom = ui_state.get(self._ZOOM_KEY, _DEFAULT_ZOOM)
        for browser in self._zoom_browsers():
            browser.zoom_requested.connect(self._step_zoom)
        add_zoom_shortcuts(self, self._step_zoom, self._reset_zoom)
        self._apply_zoom()
        self._fit_window()

    def _zoom_browsers(self) -> list[ZoomableTextBrowser]:
        """The text browsers whose default font follows the zoom."""
        raise NotImplementedError

    def _zoom_minimum_width(self) -> int:
        """Extra lower bound for the window width (for example the tab bar)."""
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
        ui_state.set(self._ZOOM_KEY, self._zoom)
        self._apply_zoom()
        self._fit_window()

    def _fit_window(self) -> None:
        """Size the window with the text; the screen limits the growth."""
        fit_scaled_dialog(
            self, self._SIZE[0], self._SIZE[1], self._zoom,
            minimum_width=self._zoom_minimum_width(),
            minimum_height=self._MINIMUM_HEIGHT,
        )

    def _apply_zoom(self) -> None:
        font = QFont(self.font())
        font.setPointSizeF(self.font().pointSizeF() * self._zoom / 100)
        for browser in self._zoom_browsers():
            browser.document().setDefaultFont(font)
        self._zoom_label.setText(f"Размер текста: {self._zoom}%  ({_ZOOM_HINT})")
