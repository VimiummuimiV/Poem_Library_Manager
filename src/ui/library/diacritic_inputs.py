"""Text inputs that put a Romanian diacritic on the letter before the cursor when ` is pressed."""
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QTextCursor
from PyQt6.QtWidgets import QLineEdit, QPlainTextEdit

from core.text.diacritics import next_diacritic_variant


def _is_diacritic_key(event) -> bool:
    return event.key() == Qt.Key.Key_QuoteLeft and event.modifiers() == Qt.KeyboardModifier.NoModifier


class DiacriticTextEdit(QPlainTextEdit):
    """A multi-line input where ` cycles the diacritic of the letter before the cursor."""

    def keyPressEvent(self, event):
        """Handle the diacritic key, pass everything else on."""
        if not _is_diacritic_key(event):
            super().keyPressEvent(event)
            return
        cursor = self.textCursor()
        cursor.clearSelection()
        line = cursor.block().text()
        position = cursor.positionInBlock()
        replacement = next_diacritic_variant(line[:position], line[position:])
        if replacement is not None:
            cursor.movePosition(QTextCursor.MoveOperation.Left, QTextCursor.MoveMode.KeepAnchor)
            cursor.insertText(replacement)
            self.setTextCursor(cursor)


class DiacriticLineEdit(QLineEdit):
    """A one-line input where ` cycles the diacritic of the letter before the cursor."""

    def keyPressEvent(self, event):
        """Handle the diacritic key, pass everything else on."""
        if not _is_diacritic_key(event):
            super().keyPressEvent(event)
            return
        position = self.cursorPosition()
        replacement = next_diacritic_variant(self.text()[:position], self.text()[position:])
        if replacement is not None:
            self.setSelection(position - 1, 1)
            self.insert(replacement)
