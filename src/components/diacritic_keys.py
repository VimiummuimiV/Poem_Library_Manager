"""The ` key puts a diacritic on a letter of every input that takes typing: titles, poems, names, searches.

The letter is the selected one when exactly one letter is selected, else the one before the cursor.
Pressing the key again goes on through the forms and back to the plain letter.
"""

from PyQt6.QtCore import QEvent, QObject, Qt
from PyQt6.QtWidgets import QApplication, QLineEdit, QPlainTextEdit, QTextEdit

from core.text.diacritics import diacritic_origin, next_diacritic_variant
from helpers.text_cursor import select_span

_INPUTS = (QLineEdit, QTextEdit, QPlainTextEdit)


def is_diacritic_key(event) -> bool:
    """True for the ` key without modifiers."""
    return event.key() == Qt.Key.Key_QuoteLeft and event.modifiers() == Qt.KeyboardModifier.NoModifier


def may_correct(edit: QLineEdit | QTextEdit | QPlainTextEdit) -> bool:
    """True when letters of the input may be replaced: it takes typing, or a reading sheet still corrects its file."""
    return not edit.isReadOnly() or getattr(edit, "corrections_allowed", False)


class DiacriticCycle:
    """Remembers the letter a run of ` presses started from, so that î goes on to â and back to i, not to a."""

    def __init__(self):
        self._origin = ""
        self._letter = ""
        self._end = 0  # where the changed letter ends in its line; 0 outside a run

    def next_variant(self, line: str, end: int) -> str | None:
        """The replacement for the letter that ends at end; continues the run when the last press left it there."""
        before = line[:end]
        origin = self._origin if end == self._end and before.endswith(self._letter) else ""
        replacement = next_diacritic_variant(before, line[end:], origin)
        if replacement is not None:
            self._origin = origin or diacritic_origin(before[-1])
            self._letter, self._end = replacement, end
        return replacement

    def reset(self) -> None:
        """Forget the run: another key was pressed."""
        self._end = 0


def _is_one_letter(selected: str) -> bool:
    return len(selected) == 1 and selected.isalpha()


def apply_diacritic(edit: QTextEdit | QPlainTextEdit, cycle: DiacriticCycle) -> None:
    """Cycle the diacritic in a multi-line input; a selected letter stays selected."""
    cursor = edit.textCursor()
    keeps_selection = _is_one_letter(cursor.selectedText())
    position = cursor.selectionEnd() if keeps_selection else cursor.position()
    block = edit.document().findBlock(position)
    end = position - block.position()
    replacement = cycle.next_variant(block.text(), end)
    if replacement is None:
        return
    select_span(cursor, position - 1, position).insertText(replacement, cursor.charFormat())
    if keeps_selection:
        select_span(cursor, position - 1, position)
    edit.setTextCursor(cursor)


def apply_line_diacritic(edit: QLineEdit, cycle: DiacriticCycle) -> None:
    """Cycle the diacritic in a one-line input; a selected letter stays selected."""
    keeps_selection = _is_one_letter(edit.selectedText())
    end = edit.selectionEnd() if keeps_selection else edit.cursorPosition()
    replacement = cycle.next_variant(edit.text(), end)
    if replacement is None:
        return
    edit.setSelection(end - 1, 1)
    edit.insert(replacement)
    if keeps_selection:
        edit.setSelection(end - 1, 1)


class _DiacriticKeys(QObject):
    """The one application-wide key filter, so that every input has the key without a line of its own."""

    def __init__(self):
        super().__init__(QApplication.instance())
        self._cycle = DiacriticCycle()
        QApplication.instance().installEventFilter(self)
        QApplication.instance().focusChanged.connect(lambda *_: self._cycle.reset())

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() != QEvent.Type.KeyPress:
            return False
        if is_diacritic_key(event) and isinstance(watched, _INPUTS) and may_correct(watched):
            apply_line = isinstance(watched, QLineEdit)
            (apply_line_diacritic if apply_line else apply_diacritic)(watched, self._cycle)
            return True
        self._cycle.reset()
        return False


def install_diacritic_keys() -> None:
    """Start serving the key in every input of the application."""
    _DiacriticKeys()
