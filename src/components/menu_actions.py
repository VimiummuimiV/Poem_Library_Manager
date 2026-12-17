"""Menu actions that show their keyboard shortcut."""

from collections.abc import Callable

from PyQt6.QtGui import QAction, QIcon, QKeySequence
from PyQt6.QtWidgets import QMenu


def add_shortcut_action(
    menu: QMenu,
    text: str,
    shortcut: QKeySequence.StandardKey | str,
    callback: Callable[[], None],
    icon: QIcon | None = None,
) -> QAction:
    """Add an action with the shortcut written beside it; a standard key shows the one of the platform.

    The key itself is bound elsewhere (`add_hotkey` or the widget's own key handling): the menu only shows it.
    """
    action = menu.addAction(text, callback)
    action.setShortcut(QKeySequence(shortcut))
    if icon is not None:
        action.setIcon(icon)
    return action
