"""The zoom keys of a window or screen: Ctrl +, Ctrl - and Ctrl 0."""

from collections.abc import Callable
from functools import partial

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QWidget

from components.hotkeys import CONTROL, CONTROL_SHIFT, add_hotkey


def add_zoom_shortcuts(owner: QWidget, step: Callable[[int], None], reset: Callable[[], None]) -> None:
    """Call step(1) or step(-1) on the zoom keys (repeating while held) and reset on Ctrl 0."""
    for modifiers in (CONTROL, CONTROL_SHIFT):  # plus is Shift and equal on most layouts
        add_hotkey(owner, modifiers, Qt.Key.Key_Equal, partial(step, 1), repeat=True)
        add_hotkey(owner, modifiers, Qt.Key.Key_Minus, partial(step, -1), repeat=True)
    add_hotkey(owner, CONTROL, Qt.Key.Key_0, reset)
