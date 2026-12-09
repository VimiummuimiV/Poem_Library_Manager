"""The zoom keys of a window or screen: Ctrl +, Ctrl - and Ctrl 0."""

from collections.abc import Callable
from functools import partial

from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import QWidget

# "=" is the unshifted "+" key
_STEP_KEYS = (("Ctrl++", 1), ("Ctrl+=", 1), ("Ctrl+-", -1))


def add_zoom_shortcuts(owner: QWidget, step: Callable[[int], None], reset: Callable[[], None]) -> None:
    """Call step(1) or step(-1) on the zoom keys (repeating while held) and reset on Ctrl 0."""
    for keys, direction in _STEP_KEYS:
        QShortcut(QKeySequence(keys), owner, partial(step, direction))
    QShortcut(QKeySequence("Ctrl+0"), owner, reset)
