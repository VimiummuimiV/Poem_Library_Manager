"""Holding a button down repeats its action; shortcuts repeat by themselves at the keyboard rate."""

from PyQt6.QtWidgets import QAbstractButton

_DELAY_MS = 350
_INTERVAL_MS = 70


def repeat_while_held(*buttons: QAbstractButton) -> None:
    """Make every button click again and again while it is held down."""
    for button in buttons:
        button.setAutoRepeat(True)
        button.setAutoRepeatDelay(_DELAY_MS)
        button.setAutoRepeatInterval(_INTERVAL_MS)
