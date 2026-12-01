"""The ` key puts a diacritic on the letter before the cursor, in one-line and multi-line inputs."""
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QTextCursor
from PyQt6.QtWidgets import QLineEdit, QTextEdit

from core.text.diacritics import next_diacritic_variant


def is_diacritic_key(event) -> bool:
    """True for the ` key without modifiers."""
    return event.key() == Qt.Key.Key_QuoteLeft and event.modifiers() == Qt.KeyboardModifier.NoModifier


def apply_diacritic(edit: QTextEdit) -> None:
    """Cycle the diacritic of the letter before the cursor of a multi-line input."""
    cursor = edit.textCursor()
    cursor.clearSelection()
    line = cursor.block().text()
    position = cursor.positionInBlock()
    replacement = next_diacritic_variant(line[:position], line[position:])
    if replacement is not None:
        cursor.movePosition(QTextCursor.MoveOperation.Left, QTextCursor.MoveMode.KeepAnchor)
        cursor.insertText(replacement, cursor.charFormat())
        edit.setTextCursor(cursor)


class DiacriticLineEdit(QLineEdit):
    """A one-line input where ` cycles the diacritic of the letter before the cursor."""

    def keyPressEvent(self, event):
        """Handle the diacritic key, pass everything else on."""
        if not is_diacritic_key(event):
            super().keyPressEvent(event)
            return
        position = self.cursorPosition()
        replacement = next_diacritic_variant(self.text()[:position], self.text()[position:])
        if replacement is not None:
            self.setSelection(position - 1, 1)
            self.insert(replacement)
