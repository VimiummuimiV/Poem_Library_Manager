"""Helpers for menu actions and widget shortcuts."""

from collections.abc import Callable

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QAction, QIcon, QKeySequence, QShortcut
from PyQt6.QtWidgets import QMenu, QWidget

_STANDARD_SHORTCUTS = {
    "Undo": QKeySequence.StandardKey.Undo,
    "Redo": QKeySequence.StandardKey.Redo,
    "Cut": QKeySequence.StandardKey.Cut,
    "Copy": QKeySequence.StandardKey.Copy,
    "Paste": QKeySequence.StandardKey.Paste,
    "SelectAll": QKeySequence.StandardKey.SelectAll,
}


def _key_sequence(shortcut: str) -> QKeySequence:
    standard_shortcut = _STANDARD_SHORTCUTS.get(shortcut)
    return QKeySequence(standard_shortcut if standard_shortcut is not None else shortcut)


def add_shortcut_action(
    menu: QMenu,
    text: str,
    shortcut: str,
    callback: Callable[[], None],
    icon: QIcon | None = None,
) -> QAction:
    """Add an action with a visible shortcut; standard-key names use the platform's native sequence."""
    action = menu.addAction(icon, text, callback) if icon is not None else menu.addAction(text, callback)
    action.setShortcut(_key_sequence(shortcut))
    return action


def add_widget_shortcut(
    owner: QWidget,
    shortcut: str,
    callback: Callable[[], None],
    context: Qt.ShortcutContext,
) -> QShortcut:
    """Bind a shortcut to a widget with the requested Qt scope."""
    binding = QShortcut(_key_sequence(shortcut), owner, callback)
    binding.setContext(context)
    return binding
