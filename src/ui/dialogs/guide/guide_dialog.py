"""The help window: one tab per view, with a text size shared by all tabs and remembered."""

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QDialogButtonBox, QTabWidget, QVBoxLayout

from components.hotkeys import NO_MODIFIER, add_hotkey
from components.scaled_dialog import ScaledTextDialog
from ui.dialogs.guide.guide_content import GUIDE_PAGES


class GuideDialog(ScaledTextDialog):
    """Shows the help, opened at the page of the current view."""

    def __init__(self, view: str, parent=None):
        super().__init__("guide_zoom", (720, 560), 360, parent)
        self.setWindowTitle("Справка")
        self._tabs = QTabWidget()
        for key, title, html in GUIDE_PAGES:
            browser = self.add_browser(html)
            self._tabs.addTab(browser, title)
            if key == view:
                self._tabs.setCurrentWidget(browser)
        buttons = QDialogButtonBox()
        buttons.addButton("Закрыть", QDialogButtonBox.ButtonRole.RejectRole)
        buttons.rejected.connect(self.reject)
        main_layout = QVBoxLayout(self)
        main_layout.addWidget(self._tabs)
        main_layout.addWidget(self.zoom_label)
        main_layout.addWidget(buttons)
        add_hotkey(self, NO_MODIFIER, Qt.Key.Key_F1, self.close, window_wide=True)  # F1 again closes it
        self.setup_zoom()

    def minimum_content_width(self) -> int:
        """All the tabs stay in view."""
        margins = self.layout().contentsMargins()
        return self._tabs.tabBar().sizeHint().width() + margins.left() + margins.right()


def show_guide(parent, view: str) -> None:
    """Open the help at the page of a view: analysis or library."""
    GuideDialog(view, parent).exec()
