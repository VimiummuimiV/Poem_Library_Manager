"""The title input of a poem sheet."""
from PyQt6.QtCore import QEvent, Qt, pyqtSignal
from PyQt6.QtGui import QKeySequence
from PyQt6.QtWidgets import QApplication, QLineEdit, QMenu

from components.suggestion_loader import SuggestionLoader
from core.text.spelling import WORD_SEPARATORS, spell_checker
from core.text.title_case import SENTENCE, change_case
from settings.config import config
from ui.library.sheet.diacritic_inputs import DiacriticLineEdit, is_diacritic_key, may_correct
from ui.library.sheet.spelling_menu import add_edit_actions, add_spelling_actions


class SheetTitleEdit(DiacriticLineEdit):
    """Tab goes to the text; title case and diacritic replacements are applied while editing."""

    word_accepted = pyqtSignal()
    tab_pressed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._suggestions = SuggestionLoader(self)

    def event(self, event):
        """Take Tab before Qt moves the focus by its own chain."""
        if (event.type() == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Tab
                and event.modifiers() == Qt.KeyboardModifier.NoModifier):
            self.tab_pressed.emit()
            return True
        return super().event(event)

    def keyPressEvent(self, event):
        """Apply the chosen title case to typed and pasted text without adding an extra undo step."""
        if is_diacritic_key(event) or self.isReadOnly():
            super().keyPressEvent(event)
            return
        if event.matches(QKeySequence.StandardKey.Paste):
            self.paste()
            event.accept()
            return
        if event.matches(QKeySequence.StandardKey.Cut):
            self.cut()
            event.accept()
            return
        if event.key() in (Qt.Key.Key_Backspace, Qt.Key.Key_Delete) and not event.modifiers():
            if self._delete(backward=event.key() == Qt.Key.Key_Backspace):
                event.accept()
                return
        modifiers = event.modifiers()
        has_shortcut_modifier = bool(
            modifiers & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.MetaModifier)
        )
        alt_gr = bool(modifiers & Qt.KeyboardModifier.ControlModifier and modifiers & Qt.KeyboardModifier.AltModifier)
        has_alt_modifier = bool(modifiers & Qt.KeyboardModifier.AltModifier)
        if event.text() and event.text().isprintable() and (
            (not has_shortcut_modifier and not has_alt_modifier) or alt_gr
        ):
            self.insert(event.text())
            if event.text() in WORD_SEPARATORS:
                self._fix_typed_word(event.text())
            event.accept()
            return
        super().keyPressEvent(event)

    def insert(self, text: str) -> None:
        """Insert text and keep the whole title in its selected capitalization style."""
        if not may_correct(self):
            return
        current = self.text()
        start, end = self._selection_range()
        candidate = current[:start] + text + current[end:]
        mode = config.get("title_case_mode", SENTENCE)
        formatted = change_case(candidate, mode)
        if formatted == candidate:
            QLineEdit.insert(self, text)
            return
        cursor_text = change_case(candidate[:start + len(text)], mode)
        self._replace_all(formatted, cursor_text)

    def correct_spelling(self) -> bool:
        """Apply every unambiguous Romanian spelling correction in the title."""
        if not config.get("autocorrect") or not may_correct(self):
            return False
        current = self.text()
        edits = spell_checker.restore_edits(current)
        if not edits:
            return False

        cursor = self._python_index(current, self.cursorPosition())
        selection_start = self.selectionStart()
        has_selection = selection_start >= 0
        if has_selection:
            selection_start = self._python_index(current, selection_start)
            selection_end = self._python_index(
                current, self.selectionStart() + self._qt_length(self.selectedText())
            )

        def adjusted(position: int, *, forward: bool = True) -> int:
            offset = 0
            for start, end, replacement in edits:
                if position <= start:
                    break
                if position < end:
                    return start + offset + (len(replacement) if forward else 0)
                offset += len(replacement) - (end - start)
            return position + offset

        cursor = adjusted(cursor)
        if has_selection:
            selection_start = adjusted(selection_start, forward=False)
            selection_end = adjusted(selection_end)
        for start, end, replacement in reversed(edits):
            self.setSelection(self._qt_length(current[:start]), self._qt_length(current[start:end]))
            QLineEdit.insert(self, replacement)

        updated = self.text()
        if has_selection:
            self.setSelection(
                self._qt_length(updated[:selection_start]),
                self._qt_length(updated[selection_start:selection_end]),
            )
        else:
            self.setCursorPosition(self._qt_length(updated[:cursor]))
        return True

    def _fix_typed_word(self, separator: str) -> None:
        """Correct the word finished by a separator, using the same rule as the poem text."""
        position = self._python_index(self.text(), self.cursorPosition()) - len(separator)
        self._correct_word_before(position)

    def _correct_word_before(self, position: int) -> bool:
        """Correct the complete word ending at a Python string position."""
        if not config.get("autocorrect") or position <= 0:
            return False
        current = self.text()
        correction = spell_checker.autocorrection_before(current[:position])
        if correction is None:
            return False
        start, end, replacement = correction
        candidate = current[:start] + replacement + current[end:]
        cursor_position = position + len(replacement) - (end - start)
        cursor_text = change_case(candidate[:cursor_position], config.get("title_case_mode", SENTENCE))
        self.setSelection(self._qt_length(current[:start]), self._qt_length(current[start:end]))
        self.insert(replacement)
        self.setCursorPosition(self._qt_length(cursor_text))
        return True

    def paste(self) -> None:
        """Paste clipboard text through the same title capitalization rule as typed text."""
        text = QApplication.clipboard().text()
        if text and not self.isReadOnly():
            self.insert(text)

    def cut(self) -> None:
        """Cut the selection and keep the title capitalization valid."""
        if self.isReadOnly() or not self.hasSelectedText():
            return
        current = self.text()
        start, end = self._selection_range()
        candidate = current[:start] + current[end:]
        mode = config.get("title_case_mode", SENTENCE)
        formatted = change_case(candidate, mode)
        if formatted == candidate:
            QLineEdit.cut(self)
            return
        self.copy()
        cursor_text = change_case(candidate[:start], mode)
        self._replace_all(formatted, cursor_text)

    def apply_case_mode(self) -> None:
        """Apply the current title capitalization setting to the existing title."""
        if self.isReadOnly():
            return
        current = self.text()
        mode = config.get("title_case_mode", SENTENCE)
        formatted = change_case(current, mode)
        if formatted != current:
            cursor = self._python_index(current, self.cursorPosition())
            self._replace_all(formatted, change_case(current[:cursor], mode))

    def contextMenuEvent(self, event):
        """Show the menu; it has no parent, as popups of a sheet must not."""
        if self.hasSelectedText():
            first, last = self.selectionStart(), self.selectionEnd()
        else:
            first = last = self.cursorPositionAt(event.pos())
        menu = QMenu()
        if may_correct(self):
            add_spelling_actions(
                menu, self._suggestions, self.text(), first, last, self._replace, self.word_accepted.emit
            )
        add_edit_actions(menu, self, self.isUndoAvailable(), self.isRedoAvailable(), self.hasSelectedText())
        menu.exec(event.globalPos())
        self._suggestions.cancel()

    def _replace(self, start: int, end: int, replacement: str) -> None:
        """Replace a spelling range and preserve the selected title case."""
        self.setSelection(start, end - start)
        self.insert(replacement)

    def _delete(self, backward: bool) -> bool:
        """Normalize the title after deleting its first letter; otherwise let QLineEdit handle deletion."""
        current = self.text()
        if self.hasSelectedText():
            start, end = self._selection_range()
        else:
            cursor = self._python_index(current, self.cursorPosition())
            start, end = (cursor - 1, cursor) if backward else (cursor, cursor + 1)
            if start < 0 or end > len(current):
                return False
        candidate = current[:start] + current[end:]
        mode = config.get("title_case_mode", SENTENCE)
        formatted = change_case(candidate, mode)
        if formatted == candidate:
            return False
        cursor_text = change_case(candidate[:start], mode)
        self._replace_all(formatted, cursor_text)
        return True

    def _replace_all(self, text: str, cursor_text: str) -> None:
        """Replace the full title as one edit and restore the cursor after the changed text."""
        self.setSelection(0, self._qt_length(self.text()))
        QLineEdit.insert(self, text)
        self.setCursorPosition(self._qt_length(cursor_text))

    def _selection_range(self) -> tuple[int, int]:
        """Return the selected range, or the cursor, as Python string positions."""
        current = self.text()
        if not self.hasSelectedText():
            cursor = self._python_index(current, self.cursorPosition())
            return cursor, cursor
        start = self._python_index(current, self.selectionStart())
        end = self._python_index(current, self.selectionStart() + self._qt_length(self.selectedText()))
        return start, end

    @staticmethod
    def _python_index(text: str, position: int) -> int:
        """Convert a Qt UTF-16 cursor position to a Python string index."""
        units = 0
        for index, character in enumerate(text):
            if units >= position:
                return index
            units += 2 if ord(character) > 0xFFFF else 1
        return len(text)

    @staticmethod
    def _qt_length(text: str) -> int:
        """Return the length Qt uses for a string cursor position."""
        return sum(2 if ord(character) > 0xFFFF else 1 for character in text)
