"""The ` key puts a diacritic on a letter of a one-line or multi-line input.

The letter is the selected one when exactly one letter is selected, else the one before the cursor.
Pressing the key again goes on through the forms and back to the plain letter.
"""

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


def apply_diacritic(edit: QTextEdit, cycle: DiacriticCycle) -> None:
    """Cycle the diacritic in a multi-line input; a selected letter stays selected."""
    cursor = edit.textCursor()
    keeps_selection = _is_one_letter(cursor.selectedText())
    position = cursor.selectionEnd() if keeps_selection else cursor.position()
    block = edit.document().findBlock(position)
    end = position - block.position()
    replacement = cycle.next_variant(block.text(), end)
    if replacement is None:
        return
    cursor.setPosition(position - 1)
    cursor.setPosition(position, QTextCursor.MoveMode.KeepAnchor)
    cursor.insertText(replacement, cursor.charFormat())
    if keeps_selection:
        cursor.setPosition(position - 1)
        cursor.setPosition(position, QTextCursor.MoveMode.KeepAnchor)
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
