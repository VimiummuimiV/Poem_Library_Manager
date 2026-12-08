"""The title input of a poem sheet."""
from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QMenu

from components.suggestion_loader import SuggestionLoader
from ui.library.sheet.diacritic_inputs import DiacriticLineEdit, may_correct
from ui.library.sheet.spelling_menu import add_edit_actions, add_spelling_actions


class SheetTitleEdit(DiacriticLineEdit):
    """The ` key, and on a right click the replacements for a selected letter or the word, then the editing actions."""

    word_accepted = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._suggestions = SuggestionLoader(self)

    def contextMenuEvent(self, event):
        """Show the menu; it has no parent, as popups of a sheet must not."""
        if self.hasSelectedText():
            first, last = self.selectionStart(), self.selectionEnd()
        else:
            first = last = self.cursorPositionAt(event.pos())
        menu = QMenu()
        if may_correct(self):
            add_spelling_actions(menu, self._suggestions, self.text(), first, last, self._replace, self.word_accepted.emit)
        add_edit_actions(menu, self, self.isUndoAvailable(), self.isRedoAvailable(), self.hasSelectedText())
        menu.exec(event.globalPos())
        self._suggestions.cancel()

    def _replace(self, start: int, end: int, replacement: str) -> None:
        self.setSelection(start, end - start)
        self.insert(replacement)
