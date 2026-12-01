"""The help window: one tab per view."""
from PyQt6.QtWidgets import QDialog, QDialogButtonBox, QTabWidget, QTextBrowser, QVBoxLayout

from ui.dialogs.guide_content import GUIDE_PAGES

_SIZE = (720, 560)


class GuideDialog(QDialog):
    """Shows the help, opened at the page of the current view."""

    def __init__(self, view: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Справка")
        self.resize(*_SIZE)
        tabs = QTabWidget()
        for key, title, html in GUIDE_PAGES:
            browser = QTextBrowser()
            browser.setHtml(html)
            tabs.addTab(browser, title)
            if key == view:
                tabs.setCurrentWidget(browser)
        buttons = QDialogButtonBox()
        buttons.addButton("Закрыть", QDialogButtonBox.ButtonRole.RejectRole)

        main_layout = QVBoxLayout(self)
        main_layout.addWidget(tabs)
        main_layout.addWidget(buttons)
        buttons.rejected.connect(self.reject)


def show_guide(parent, view: str) -> None:
    """Open the help at the page of a view: analysis or library."""
    GuideDialog(view, parent).exec()
