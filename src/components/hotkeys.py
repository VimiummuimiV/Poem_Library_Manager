"""Layout-independent checks for Qt keyboard events."""

from collections.abc import Callable

from PyQt6.QtCore import QEvent, QObject, Qt
from PyQt6.QtGui import QKeyEvent
from PyQt6.QtWidgets import QApplication, QWidget

CONTROL = Qt.KeyboardModifier.ControlModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier
ALT = Qt.KeyboardModifier.AltModifier
CONTROL_SHIFT = CONTROL | SHIFT
CONTROL_ALT = CONTROL | ALT
SHIFT_ALT = SHIFT | ALT
CONTROL_SHIFT_ALT = CONTROL | SHIFT | ALT


def event_matches_key(event, key: Qt.Key) -> bool:
    """Match a Qt key through both the Qt symbol and the platform virtual key."""
    native_key = event.nativeVirtualKey()
    return event.key() == key or bool(native_key and native_key == key)


def event_matches_modifier_key(event, key: Qt.Key, modifier: Qt.KeyboardModifier) -> bool:
    """Match an exact modifier combination, so another modifier cannot trigger it."""
    return event.modifiers() == modifier and event_matches_key(event, key)


class _HotkeyFilter(QObject):
    """Run one layout-independent hotkey while its owner or a child has focus."""

    def __init__(
        self,
        owner: QWidget,
        key: Qt.Key,
        modifiers: Qt.KeyboardModifier,
        action: Callable[[], None],
    ):
        super().__init__(owner)
        self._owner = owner
        self._key = key
        self._modifiers = modifiers
        self._action = action

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() != QEvent.Type.KeyPress or not isinstance(event, QKeyEvent) or not self._owner.isVisible():
            return False
        focus = QApplication.focusWidget()
        if (
            focus is None
            or (focus is not self._owner and not self._owner.isAncestorOf(focus))
            or not event_matches_modifier_key(event, self._key, self._modifiers)
        ):
            return False
        self._action()
        return True


def add_hotkey(
    owner: QWidget,
    modifiers: Qt.KeyboardModifier,
    key: Qt.Key,
    action: Callable[[], None],
) -> None:
    """Register a layout-independent key combination scoped to `owner` and its children."""
    application = QApplication.instance()
    application.installEventFilter(_HotkeyFilter(owner, key, modifiers, action))
