"""The help window: one tab per view, with a text size shared by all tabs and remembered."""
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QFont, QKeySequence, QShortcut
from PyQt6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QTabWidget, QTextBrowser, QVBoxLayout

from components.zoom_shortcuts import add_zoom_shortcuts
from core.state.ui_state import ui_state
from ui.dialogs.guide_content import GUIDE_PAGES

_SIZE = (720, 560)  # at 100% text size
_MINIMUM_HEIGHT = 360
_SCREEN_SHARE = 0.9
_ZOOM_KEY = "guide_zoom"
_DEFAULT_ZOOM = 100
_ZOOM_LIMITS = (70, 250)
_ZOOM_STEP = 10


class _GuideBrowser(QTextBrowser):
    zoom_requested = pyqtSignal(int)

    def wheelEvent(self, event):
        """Ctrl + wheel changes the text size."""
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.zoom_requested.emit(1 if event.angleDelta().y() > 0 else -1)
            event.accept()
        else:
            super().wheelEvent(event)


class GuideDialog(QDialog):
    """Shows the help, opened at the page of the current view."""

    def __init__(self, view: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Справка")
        self._browsers: list[_GuideBrowser] = []
        self._zoom = ui_state.get(_ZOOM_KEY, _DEFAULT_ZOOM)
        self._tabs = QTabWidget()
        for key, title, html in GUIDE_PAGES:
            browser = _GuideBrowser()
            browser.setHtml(html)
            browser.zoom_requested.connect(self._step_zoom)
            self._browsers.append(browser)
            self._tabs.addTab(browser, title)
            if key == view:
                self._tabs.setCurrentWidget(browser)
        self._zoom_label = QLabel()
        self._zoom_label.setObjectName("mutedLabel")
        buttons = QDialogButtonBox()
        buttons.addButton("Закрыть", QDialogButtonBox.ButtonRole.RejectRole)

        main_layout = QVBoxLayout(self)
        main_layout.addWidget(self._tabs)
        main_layout.addWidget(self._zoom_label)
        main_layout.addWidget(buttons)
        buttons.rejected.connect(self.reject)
        add_zoom_shortcuts(self, self._step_zoom, self._reset_zoom)
        QShortcut(QKeySequence.StandardKey.HelpContents, self, self.close)  # F1 again closes it
        self._apply_zoom()
        self._fit_window()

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
        ui_state.set(_ZOOM_KEY, self._zoom)
        self._apply_zoom()
        self._fit_window()

    def _fit_window(self) -> None:
        """Size the window with the text: the tabs always fit, the screen limits the growth."""
        area = self.screen().availableGeometry()
        margins = self.layout().contentsMargins()
        minimum_width = self._tabs.tabBar().sizeHint().width() + margins.left() + margins.right()
        scale = self._zoom / 100
        width = min(max(int(_SIZE[0] * scale), minimum_width), int(area.width() * _SCREEN_SHARE))
        height = min(max(int(_SIZE[1] * scale), _MINIMUM_HEIGHT), int(area.height() * _SCREEN_SHARE))
        frame = self.frameGeometry()
        center = frame.center()
        self.resize(width, height)
        if self.isVisible():
            # grow and shrink around the middle, and stay on the screen
            frame = self.frameGeometry()
            frame.moveCenter(center)
            left = max(area.left(), min(frame.left(), area.right() + 1 - frame.width()))
            top = max(area.top(), min(frame.top(), area.bottom() + 1 - frame.height()))
            self.move(left, top)

    def _apply_zoom(self) -> None:
        for browser in self._browsers:
            font = QFont(self.font())
            font.setPointSizeF(self.font().pointSizeF() * self._zoom / 100)
            browser.document().setDefaultFont(font)
        self._zoom_label.setText(f"Размер текста: {self._zoom}%  (Ctrl +, Ctrl −, Ctrl 0, Ctrl + колесо)")


def show_guide(parent, view: str) -> None:
    """Open the help at the page of a view: analysis or library."""
    GuideDialog(view, parent).exec()
