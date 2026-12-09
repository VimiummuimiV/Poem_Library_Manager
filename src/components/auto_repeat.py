"""Holding a button or a key repeats its action: once after a delay, then at a steady rate; the same pace everywhere."""

from collections.abc import Callable

from PyQt6.QtCore import QObject, QTimer
from PyQt6.QtWidgets import QAbstractButton

_DELAY_MS = 350
_INTERVAL_MS = 70


def repeat_while_held(*buttons: QAbstractButton) -> None:
    """Make every button click again and again while it is held down."""
    for button in buttons:
        button.setAutoRepeat(True)
        button.setAutoRepeatDelay(_DELAY_MS)
        button.setAutoRepeatInterval(_INTERVAL_MS)


class HeldRepeater(QObject):
    """Calls an action again and again after start() until stop(), at the pace of the buttons of repeat_while_held."""

    def __init__(self, action: Callable[[], None], parent: QObject | None = None):
        super().__init__(parent)
        self._action = action
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._repeat)

    def start(self) -> None:
        """Begin waiting for the delay; the first call of the action comes after it."""
        self._timer.start(_DELAY_MS)

    def stop(self) -> None:
        """Stop repeating."""
        self._timer.stop()

    def _repeat(self) -> None:
        self._timer.start(_INTERVAL_MS)  # first, so that the action can stop it
        self._action()
