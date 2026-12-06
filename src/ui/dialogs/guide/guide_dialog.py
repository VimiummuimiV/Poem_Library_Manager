"""The help window: one tab per view, with a text size shared by all tabs and remembered."""
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import QDialogButtonBox, QLabel, QTabWidget, QVBoxLayout

from components.scaled_dialog import ScaledTextDialog, ZoomableTextBrowser
from ui.dialogs.guide.guide_content import GUIDE_PAGES


class GuideDialog(ScaledTextDialog):
    """Shows the help, opened at the page of the current view."""

    _SIZE = (720, 560)
    _MINIMUM_HEIGHT = 360
    _ZOOM_KEY = "guide_zoom"

    def __init__(self, view: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Справка")
        self._browsers: list[ZoomableTextBrowser] = []
        self._tabs = QTabWidget()
        for key, title, html in GUIDE_PAGES:
            browser = ZoomableTextBrowser()
            browser.setHtml(html)
            self._browsers.append(browser)
            self._tabs.addTab(browser, title)
            if key == view:
                self._tabs.setCurrentWidget(browser)
        zoom_label = QLabel()
        buttons = QDialogButtonBox()
        buttons.addButton("Закрыть", QDialogButtonBox.ButtonRole.RejectRole)

        main_layout = QVBoxLayout(self)
        main_layout.addWidget(self._tabs)
        main_layout.addWidget(zoom_label)
        main_layout.addWidget(buttons)
        buttons.rejected.connect(self.reject)
        QShortcut(QKeySequence.StandardKey.HelpContents, self, self.close)  # F1 again closes it
        self._setup_zoom(zoom_label)

    def _zoom_browsers(self) -> list[ZoomableTextBrowser]:
        return self._browsers

    def _zoom_minimum_width(self) -> int:
        margins = self.layout().contentsMargins()
        return self._tabs.tabBar().sizeHint().width() + margins.left() + margins.right()


def show_guide(parent, view: str) -> None:
    """Open the help at the page of a view: analysis or library."""
    GuideDialog(view, parent).exec()
