"""A button that shows itself while a scrollable view is not at its top and scrolls it there."""
from PyQt6.QtWidgets import QAbstractScrollArea

from components.icon_button import IconButton


class ScrollTopButton(IconButton):
    """Hidden at the top of the view, visible below it; a click scrolls to the top."""

    def __init__(self, view: QAbstractScrollArea, parent=None):
        super().__init__("line/arrow-up-line.svg", "К началу списка", parent=parent)
        self._scroll_bar = view.verticalScrollBar()
        self._scroll_bar.valueChanged.connect(self._update)
        self.clicked.connect(self._scroll_to_top)
        self._update()

    def _scroll_to_top(self) -> None:
        self._scroll_bar.setValue(self._scroll_bar.minimum())

    def _update(self) -> None:
        self.setVisible(self._scroll_bar.value() > self._scroll_bar.minimum())
