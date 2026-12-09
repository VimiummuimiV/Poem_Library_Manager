"""The title input of a poem sheet."""

from PyQt6.QtCore import QEvent, QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPen, QPolygonF
from PyQt6.QtWidgets import QLineEdit, QMenu

from components.suggestion_loader import SuggestionLoader
from core.text.cleanup import tidy
from core.text.rich_edit import Edit
from core.text.spelling import WORD_SEPARATORS, spell_checker
from core.text.title_case import change_case
from settings.config import config
from themes.theme import theme_manager
from ui.library.sheet.diacritic_inputs import DiacriticCycle, apply_line_diacritic, is_diacritic_key, may_correct
from ui.library.sheet.spell_highlighter import marked_spans
from ui.library.sheet.spelling_menu import add_edit_actions, add_spelling_actions

_WAVE_STEP = 3  # half of a wave length, in pixels
_WAVE_HEIGHT = 3
_WAVE_WIDTH = 1.5


class SheetTitleEdit(QLineEdit):
    """Tab goes to the text; the title case and the spelling marks and corrections follow the editing."""

    word_accepted = pyqtSignal()
    tab_pressed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.corrections_allowed = False  # a read-only title that still replaces letters, set by the sheet
        self._diacritic_cycle = DiacriticCycle()
        self._suggestions = SuggestionLoader(self)
        self.textEdited.connect(self._keep_case)

    def event(self, event):
        """Take Tab before Qt moves the focus by its own chain."""
        if (
            event.type() == QEvent.Type.KeyPress
            and event.key() == Qt.Key.Key_Tab
            and event.modifiers() == Qt.KeyboardModifier.NoModifier
        ):
            self.tab_pressed.emit()
            return True
        return super().event(event)

    def keyPressEvent(self, event):
        """Diacritic key; autocorrection after a word is finished."""
        if is_diacritic_key(event) and may_correct(self):
            apply_line_diacritic(self, self._diacritic_cycle)
            return
        self._diacritic_cycle.reset()
        super().keyPressEvent(event)
        typed = event.text()
        if typed.isprintable() and typed and typed in WORD_SEPARATORS and not self.isReadOnly():
            self._correct_typed_word()

    def correct_spelling(self) -> None:
        """Tidy the finished title and apply every unambiguous Romanian spelling correction."""
        if not may_correct(self):
            return
        text = tidy(self.text(), mixed_letters=config.get("fix_mixed_letters"), spaces=config.get("live_cleanup"))
        self._rewrite(text)
        if config.get("autocorrect"):
            self._apply_corrections(spell_checker.restore_edits(self.text()))

    def apply_case_mode(self) -> None:
        """Apply the chosen title case to the existing title."""
        if not self.isReadOnly():
            self._rewrite(change_case(self.text(), config.get("title_case_mode")))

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

    def paintEvent(self, event):
        """Mark the misspelled words as in the text: a tint and a wavy line (QLineEdit has no highlighter)."""
        words = self._marked_words()
        tokens = theme_manager.tokens
        if words:  # the tint goes under the text: the title has no background of its own
            painter = QPainter(self)
            for word in words:
                painter.fillRect(word, QColor(tokens["spelling_tint"]))
            painter.end()
        super().paintEvent(event)
        if not words:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(tokens["spelling_line"]), _WAVE_WIDTH))
        for word in words:
            painter.drawPolyline(
                QPolygonF(
                    [
                        QPointF(x, word.bottom() - (_WAVE_HEIGHT if number % 2 else 0))
                        for number, x in enumerate(range(int(word.left()), int(word.right()) + 1, _WAVE_STEP))
                    ]
                )
            )

    def _marked_words(self) -> list[QRectF]:
        """Where the visible parts of the misspelled words are."""
        text = self.text()
        spans = marked_spans(text, self.cursorPosition() if self.hasFocus() else -1)
        if not spans:
            return []
        metrics = self.fontMetrics()
        cursor = self.cursorRect()  # the only clue Qt gives to where the (scrolled, aligned) text begins
        origin = cursor.center().x() - metrics.horizontalAdvance(text[: self.cursorPosition()])
        height = min(metrics.height(), self.height() - 1 - cursor.top())
        visible = QRectF(self.contentsRect())
        words = [
            QRectF(
                origin + metrics.horizontalAdvance(text[:start]),
                cursor.top(),
                metrics.horizontalAdvance(text[start:end]),
                height,
            )
            & visible
            for start, end in spans
        ]
        return [word for word in words if not word.isEmpty()]

    def _keep_case(self) -> None:
        """Keep the chosen title case through typing, pasting and deleting; an undo is left as it is."""
        if not self.isRedoAvailable():
            self._rewrite(change_case(self.text(), config.get("title_case_mode")))

    def _rewrite(self, text: str) -> None:
        """Replace the whole title as one undo step, the cursor staying at its position."""
        if text == self.text():
            return
        position = self.cursorPosition()
        self.selectAll()
        self.insert(text)
        self.setCursorPosition(position)

    def _correct_typed_word(self) -> None:
        """Correct the word finished by the typed separator, by the same rule as in the poem text."""
        if not config.get("autocorrect"):
            return
        correction = spell_checker.autocorrection_before(self.text()[: self.cursorPosition() - 1])
        if correction:
            self._apply_corrections([correction])

    def _apply_corrections(self, edits: list[Edit]) -> None:
        """Replace words; a correction keeps the length of its word, so the cursor and the selection stay put."""
        position, start, selected = self.cursorPosition(), self.selectionStart(), len(self.selectedText())
        for edit_start, edit_end, replacement in edits:
            self._replace(edit_start, edit_end, replacement)
        if start >= 0:
            self.setSelection(start, selected)
        else:
            self.setCursorPosition(position)

    def _replace(self, start: int, end: int, replacement: str) -> None:
        self.setSelection(start, end - start)
        self.insert(replacement)
