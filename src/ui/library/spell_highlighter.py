"""Wavy underline under the words the dictionary does not know."""
from PyQt6.QtGui import QColor, QSyntaxHighlighter, QTextCharFormat
from PyQt6.QtWidgets import QTextEdit

from core.text.spelling import WORD_PATTERN, spell_checker
from settings.config import config
from themes.theme import theme_manager


class SpellHighlighter(QSyntaxHighlighter):
    """Marks misspelled words; the word being typed is left alone until the cursor leaves it."""

    def __init__(self, edit: QTextEdit):
        super().__init__(edit.document())
        self._edit = edit
        self._cursor_block = 0
        edit.cursorPositionChanged.connect(self._on_cursor_moved)

    def highlightBlock(self, text: str):
        """Underline the unknown words of one line."""
        if not config.get("spell_check") or not spell_checker.is_ready:
            return
        cursor = self._edit.textCursor()
        typing_end = cursor.positionInBlock() if cursor.block() == self.currentBlock() and self._edit.hasFocus() else -1
        error_format = QTextCharFormat()
        error_format.setUnderlineStyle(QTextCharFormat.UnderlineStyle.WaveUnderline)
        error_format.setUnderlineColor(QColor(theme_manager.tokens["spelling_error"]))
        for match in WORD_PATTERN.finditer(text):
            if match.end() != typing_end and not spell_checker.is_correct(match.group()):
                self.setFormat(match.start(), match.end() - match.start(), error_format)

    def _on_cursor_moved(self) -> None:
        document = self.document()
        previous = document.findBlockByNumber(self._cursor_block)
        self._cursor_block = self._edit.textCursor().blockNumber()
        for block in (previous, document.findBlockByNumber(self._cursor_block)):
            if block.isValid():
                self.rehighlightBlock(block)
