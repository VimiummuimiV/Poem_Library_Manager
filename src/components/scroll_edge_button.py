"""A button that scrolls a view to its far end: down while the view is in its upper half, up otherwise."""
from PyQt6.QtWidgets import QAbstractScrollArea

from components.icon_button import IconButton

_TO_TOP = ("line/arrow-up-line.svg", "К началу списка")
_TO_BOTTOM = ("line/arrow-down-line.svg", "К концу списка")


class ScrollEdgeButton(IconButton):
    """Hidden when the view does not scroll; a click goes to the end the arrow points at."""

    def __init__(self, view: QAbstractScrollArea, parent=None):
        super().__init__(*_TO_BOTTOM, parent=parent)
        self._scroll_bar = view.verticalScrollBar()
        self._scroll_bar.valueChanged.connect(self._update)
        self._scroll_bar.rangeChanged.connect(self._update)
        self.clicked.connect(self._scroll)
        self._update()

    def _points_up(self) -> bool:
        """True past the middle of the range, where the top is the end ahead."""
        middle = (self._scroll_bar.minimum() + self._scroll_bar.maximum()) / 2
        return self._scroll_bar.value() > middle

    def _scroll(self) -> None:
        edge = self._scroll_bar.minimum() if self._points_up() else self._scroll_bar.maximum()
        self._scroll_bar.setValue(edge)

    def _update(self, *_) -> None:
        self.setVisible(self._scroll_bar.maximum() > self._scroll_bar.minimum())
        icon_name, tooltip = _TO_TOP if self._points_up() else _TO_BOTTOM
        self.set_icon_name(icon_name, tooltip)
