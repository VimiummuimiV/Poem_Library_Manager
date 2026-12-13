"""The zoom keys of a window or screen: Ctrl +, Ctrl -, Ctrl 0, Ctrl 9 (fit the width) and Ctrl 8 (flow of pages)."""

from collections.abc import Callable
from functools import partial

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QWidget

from components.hotkeys import CONTROL, CONTROL_SHIFT, add_hotkey


def add_zoom_shortcuts(
    owner: QWidget,
    step: Callable[[int], None],
    reset: Callable[[], None],
    fit: Callable[[], None] | None = None,
    flow: Callable[[], None] | None = None,
) -> None:
    """Call step(1) or step(-1) on the zoom keys (repeating while held), reset on Ctrl 0, fit on Ctrl 9,
    flow on Ctrl 8."""
    for modifiers in (CONTROL, CONTROL_SHIFT):  # plus is Shift and equal on most layouts
        add_hotkey(owner, modifiers, Qt.Key.Key_Equal, partial(step, 1), repeat=True)
        add_hotkey(owner, modifiers, Qt.Key.Key_Minus, partial(step, -1), repeat=True)
    add_hotkey(owner, CONTROL, Qt.Key.Key_0, reset)
    if fit is not None:
        add_hotkey(owner, CONTROL, Qt.Key.Key_9, fit)
    if flow is not None:
        add_hotkey(owner, CONTROL, Qt.Key.Key_8, flow)
