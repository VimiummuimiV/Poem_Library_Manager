"""The zoom keys of a window or screen: Ctrl +, Ctrl - and Ctrl 0."""

from collections.abc import Callable

from PyQt6.QtCore import QEvent, QObject, Qt
from PyQt6.QtGui import QKeyEvent
from PyQt6.QtWidgets import QApplication, QWidget

_VK_0 = 0x30
_VK_DIRECTIONS = {0xBB: 1, 0xBD: -1}
_KEY_DIRECTIONS = {Qt.Key.Key_Plus: 1, Qt.Key.Key_Equal: 1, Qt.Key.Key_Minus: -1}


class _ZoomEventFilter(QObject):
    """Catch zoom keys through Windows virtual keys, including layouts with another +/-."""

    def __init__(self, owner: QWidget, step: Callable[[int], None], reset: Callable[[], None]):
        super().__init__(owner)
        self._owner = owner
        self._step = step
        self._reset = reset

    def eventFilter(self, _watched: QObject, event: QEvent) -> bool:
        if event.type() != QEvent.Type.KeyPress or not isinstance(event, QKeyEvent) or not self._owner.isVisible():
            return False
        focus = QApplication.focusWidget()
        if (
            focus is None
            or (focus is not self._owner and not self._owner.isAncestorOf(focus))
            or event.modifiers() != Qt.KeyboardModifier.ControlModifier
        ):
            return False

        if event.nativeVirtualKey() == _VK_0:
            self._reset()
            return True

        direction = _VK_DIRECTIONS.get(event.nativeVirtualKey())
        if direction is None:
            direction = _KEY_DIRECTIONS.get(event.key())
        if direction is None:
            return False
        self._step(direction)
        return True


def add_zoom_shortcuts(owner: QWidget, step: Callable[[int], None], reset: Callable[[], None]) -> None:
    """Call step(1) or step(-1) on the zoom keys (repeating while held) and reset on Ctrl 0."""
    application = QApplication.instance()
    application.installEventFilter(_ZoomEventFilter(owner, step, reset))
