"""The ` key puts a diacritic on the letter before the cursor, in one-line and multi-line inputs; pressing it again goes on through the forms and back to the plain letter."""
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QTextCursor
from PyQt6.QtWidgets import QLineEdit, QTextEdit

from core.text.diacritics import diacritic_origin, next_diacritic_variant


def is_diacritic_key(event) -> bool:
    """True for the ` key without modifiers."""
    return event.key() == Qt.Key.Key_QuoteLeft and event.modifiers() == Qt.KeyboardModifier.NoModifier


def may_correct(edit: QTextEdit | QLineEdit) -> bool:
    """True when letters of the input may be replaced: it takes typing, or a reading sheet still corrects its file."""
    return not edit.isReadOnly() or edit.corrections_allowed


class DiacriticCycle:
    """Remembers the letter a run of ` presses started from, so that î goes on to â and back to i, not to a."""

    def __init__(self):
        self._origin = ""
        self._letter = ""

    def next_variant(self, before: str, following: str) -> str | None:
        """The replacement for the last letter of before; continues the run when the last press left that letter."""
        continuing = bool(before) and before[-1] == self._letter
        origin = self._origin if continuing else ""
        replacement = next_diacritic_variant(before, following, origin)
        if replacement is not None:
            self._origin = origin or diacritic_origin(before[-1])
            self._letter = replacement
        return replacement

    def reset(self) -> None:
        """Forget the run: another key was pressed."""
        self._letter = ""


def apply_diacritic(edit: QTextEdit, cycle: DiacriticCycle) -> None:
    """Cycle the diacritic of the letter before the cursor of a multi-line input."""
    cursor = edit.textCursor()
    cursor.clearSelection()
    line = cursor.block().text()
    position = cursor.positionInBlock()
    replacement = cycle.next_variant(line[:position], line[position:])
    if replacement is not None:
        cursor.movePosition(QTextCursor.MoveOperation.Left, QTextCursor.MoveMode.KeepAnchor)
        cursor.insertText(replacement, cursor.charFormat())
        edit.setTextCursor(cursor)


class DiacriticLineEdit(QLineEdit):
    """A one-line input where ` cycles the diacritic of the letter before the cursor."""

    def __init__(self, *args):
        super().__init__(*args)
        self._cycle = DiacriticCycle()
        self.corrections_allowed = False  # a read-only input that still replaces letters, set by the sheet

    def keyPressEvent(self, event):
        """Handle the diacritic key, pass everything else on."""
        if not is_diacritic_key(event) or not may_correct(self):
            self._cycle.reset()
            super().keyPressEvent(event)
            return
        position = self.cursorPosition()
        replacement = self._cycle.next_variant(self.text()[:position], self.text()[position:])
        if replacement is not None:
            self.setSelection(position - 1, 1)
            self.insert(replacement)
