"""Layout-independent hotkeys: a letter or digit is the physical key (its place on a QWERTY keyboard), whatever it prints."""

import sys
import weakref
from collections.abc import Callable
from dataclasses import dataclass
from functools import cache, partial

from PyQt6.QtCore import QEvent, QObject, Qt
from PyQt6.QtGui import QGuiApplication, QKeyEvent
from PyQt6.QtWidgets import (
    QApplication,
    QGraphicsProxyWidget,
    QGraphicsView,
    QLineEdit,
    QPlainTextEdit,
    QTextEdit,
    QWidget,
)

from components.auto_repeat import HeldRepeater

NO_MODIFIER = Qt.KeyboardModifier.NoModifier
CONTROL = Qt.KeyboardModifier.ControlModifier
CONTROL_SHIFT = CONTROL | Qt.KeyboardModifier.ShiftModifier

# The number pad and the layout group are not part of a combination: Ctrl+numpad plus is Ctrl plus.
_IGNORED_MODIFIERS = Qt.KeyboardModifier.KeypadModifier | Qt.KeyboardModifier.GroupSwitchModifier
# Scan codes are the places of the keys, the same for every layout: the rows of digits and letters of a QWERTY
# keyboard (Windows codes; Linux adds 8 to the evdev codes, which are the same numbers). Qt.Key of a letter or digit
# is its character, so the table gives the Qt key directly. Elsewhere (macOS) the character of the layout is used.
_SCAN_ROWS = ((0x02, "1234567890"), (0x10, "QWERTYUIOP"), (0x1E, "ASDFGHJKL"), (0x2C, "ZXCVBNM"))
_SCAN_OFFSET = 8 if sys.platform.startswith("linux") else 0
_HAS_SCAN_CODES = sys.platform == "win32" or sys.platform.startswith("linux")
_KEY_OF_SCAN_CODE = {
    first + _SCAN_OFFSET + index: ord(character)
    for first, row in _SCAN_ROWS
    for index, character in enumerate(row)
    if _HAS_SCAN_CODES
}
# Plus and underscore are the shifted forms of the keys of equal and minus on most layouts.
_SHIFTED_KEYS = {Qt.Key.Key_Plus.value: Qt.Key.Key_Equal.value, Qt.Key.Key_Underscore.value: Qt.Key.Key_Minus.value}


def physical_key(event: QKeyEvent) -> int:
    """The Qt key of the place of a letter or digit key; any other key is what it prints."""
    key = _KEY_OF_SCAN_CODE.get(event.nativeScanCode())
    if key is not None:
        return key
    return _SHIFTED_KEYS.get(event.key(), event.key())


def event_modifiers(event: QKeyEvent) -> Qt.KeyboardModifier:
    """The modifiers of the combination, without the number pad flag."""
    return event.modifiers() & ~_IGNORED_MODIFIERS


def event_matches_modifier_key(event: QKeyEvent, key: Qt.Key, modifiers: Qt.KeyboardModifier) -> bool:
    """Match an exact modifier combination, so another modifier cannot trigger it."""
    return event_modifiers(event) == modifiers and physical_key(event) == key


def is_typing() -> bool:
    """True while the keyboard is in an input that takes typing, on a sheet of a desk too."""
    focus = QApplication.focusWidget()
    if isinstance(focus, QGraphicsView) and focus.scene() is not None:
        item = focus.scene().focusItem()  # Qt names the view, not the input of a proxy widget on it
        if isinstance(item, QGraphicsProxyWidget):
            focus = item.widget().focusWidget()
    return isinstance(focus, (QLineEdit, QTextEdit, QPlainTextEdit)) and not focus.isReadOnly()


@dataclass(eq=False)
class _Hotkey:
    owner: weakref.ref
    key: int
    modifiers: Qt.KeyboardModifier
    action: Callable[[], None]
    repeat: bool
    window_wide: bool
    outside_text: bool

    def is_active(self) -> bool:
        """True while the owner is shown and has the focus (or its window is active, for a window-wide key)."""
        owner = self.owner()
        if not owner.isVisible() or (self.outside_text and is_typing()):
            return False
        if self.window_wide:
            return QApplication.activeWindow() is owner.window()
        focus = QApplication.focusWidget()
        # a dialog opened over the owner is its child by parent, but its keys are not the owner's
        return focus is not None and focus.window() is owner.window() and (focus is owner or owner.isAncestorOf(focus))


class _HotkeyDispatcher(QObject):
    """The one application-wide key filter: a key press costs one lookup, not one filter per hotkey."""

    def __init__(self):
        super().__init__(QApplication.instance())
        self._hotkeys: list[_Hotkey] = []
        self._held: _Hotkey | None = None
        self._repeater = HeldRepeater(self._repeat_held, self)
        QApplication.instance().installEventFilter(self)

    def add(self, hotkey: _Hotkey, owner: QWidget) -> None:
        """Start serving a hotkey until its owner is destroyed."""
        self._hotkeys.append(hotkey)
        owner.destroyed.connect(partial(self._forget, hotkey))

    def eventFilter(self, _watched: QObject, event: QEvent) -> bool:
        kind = event.type()
        if kind == QEvent.Type.KeyPress and isinstance(event, QKeyEvent):
            return self._on_press(event)
        if kind == QEvent.Type.KeyRelease and isinstance(event, QKeyEvent):
            if self._held is not None and not event.isAutoRepeat() and physical_key(event) == self._held.key:
                self._stop_holding()
        return False

    def _on_press(self, event: QKeyEvent) -> bool:
        if QApplication.activePopupWidget() is not None:  # a menu or a list owns the keys
            return False
        key, modifiers = physical_key(event), event_modifiers(event)
        hotkey = next(
            (item for item in self._hotkeys if item.key == key and item.modifiers == modifiers and item.is_active()),
            None,
        )
        if hotkey is None:
            return False
        if event.isAutoRepeat():  # the repeater repeats at the pace of the buttons, not at the rate of the system
            return True
        hotkey.action()
        if hotkey.repeat:
            self._held = hotkey
            self._repeater.start()
        return True

    def _repeat_held(self) -> None:
        held = self._held
        modifiers = QGuiApplication.keyboardModifiers() & ~_IGNORED_MODIFIERS
        if held is None or not held.is_active() or modifiers != held.modifiers:
            self._stop_holding()  # the focus moved or a modifier was let go, and no key release came
            return
        held.action()

    def _stop_holding(self) -> None:
        self._held = None
        self._repeater.stop()

    def _forget(self, hotkey: _Hotkey, _destroyed: QObject | None = None) -> None:
        self._hotkeys.remove(hotkey)
        if self._held is hotkey:
            self._stop_holding()


@cache
def _dispatcher() -> _HotkeyDispatcher:
    return _HotkeyDispatcher()


def add_hotkey(
    owner: QWidget,
    modifiers: Qt.KeyboardModifier,
    key: Qt.Key,
    action: Callable[[], None],
    repeat: bool = False,
    window_wide: bool = False,
    outside_text: bool = False,
) -> None:
    """Run action on a key combination while owner or a child has the focus, or while its window is active when
    `window_wide`; with `repeat` a held key repeats the action like a held button, with `outside_text` the key is left
    to an input that takes typing.
    """
    hotkey = _Hotkey(weakref.ref(owner), key.value, modifiers, action, repeat, window_wide, outside_text)
    _dispatcher().add(hotkey, owner)
