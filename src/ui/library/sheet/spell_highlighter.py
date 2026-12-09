"""Display-only formats of a sheet: tinted, wavy-underlined unknown words, readable colored text."""

from PyQt6.QtGui import QColor, QSyntaxHighlighter, QTextCharFormat, QTextCursor, QTextFormat
from PyQt6.QtWidgets import QTextEdit

from core.text.spelling import spell_checker
from settings.config import config
from themes.contrast import contrast_ratio, readable_color
from themes.theme import theme_manager

_READABLE_CONTRAST = 3.5
# uncolored text on a highlight becomes almost black or white
_PLAIN_TEXT_CONTRAST = 12.0


def marked_spans(text: str, typing_end: int) -> list[tuple[int, int]]:
    """The misspelled words to mark in a line; the one that ends at typing_end is still being typed."""
    if not config.get("spell_check") or not spell_checker.is_ready:
        return []
    return [span for span in spell_checker.misspelled_spans(text) if span[1] != typing_end]


class SpellHighlighter(QSyntaxHighlighter):
    """Marks misspelled words (not the one being typed) and never changes the document itself."""

    def __init__(self, edit: QTextEdit):
        super().__init__(edit.document())
        self._edit = edit
        self._cursor_block = 0
        edit.cursorPositionChanged.connect(self._on_cursor_moved)
        theme_manager.theme_changed.connect(self.rehighlight)

    def highlightBlock(self, text: str):
        """Format one line."""
        self._keep_text_readable()
        cursor = self._edit.textCursor()
        typing_end = cursor.positionInBlock() if cursor.block() == self.currentBlock() and self._edit.hasFocus() else -1
        tokens = theme_manager.tokens
        for start, end in marked_spans(text, typing_end):
            error_format = QTextCharFormat(self.format(start))
            error_format.setUnderlineStyle(QTextCharFormat.UnderlineStyle.WaveUnderline)
            error_format.setUnderlineColor(QColor(tokens["spelling_line"]))
            if not self._has_highlight(start):
                error_format.setBackground(QColor(tokens["spelling_tint"]))
            self.setFormat(start, end - start, error_format)

    def _has_highlight(self, position: int) -> bool:
        """True when the text at the position of the line carries a highlight of its own."""
        cursor = QTextCursor(self.currentBlock())
        cursor.setPosition(self.currentBlock().position() + position + 1)
        return cursor.charFormat().hasProperty(QTextFormat.Property.BackgroundBrush)

    def _keep_text_readable(self) -> None:
        """Recolor on screen the text whose own colors would vanish on the paper or on its highlight."""
        paper = QColor(theme_manager.tokens["paper_bg"])
        default_text = QColor(theme_manager.tokens["paper_text"])
        block = self.currentBlock()
        iterator = block.begin()
        while not iterator.atEnd():
            fragment = iterator.fragment()
            iterator += 1
            text_format = fragment.charFormat()
            has_color = text_format.hasProperty(QTextFormat.Property.ForegroundBrush)
            has_highlight = text_format.hasProperty(QTextFormat.Property.BackgroundBrush)
            if not has_color and not has_highlight:
                continue
            behind = text_format.background().color() if has_highlight else paper
            shown = text_format.foreground().color() if has_color else default_text
            if contrast_ratio(shown, behind) >= _READABLE_CONTRAST:
                continue
            readable_format = QTextCharFormat()
            readable_format.setForeground(
                readable_color(shown, behind, _READABLE_CONTRAST if has_color else _PLAIN_TEXT_CONTRAST)
            )
            self.setFormat(fragment.position() - block.position(), fragment.length(), readable_format)

    def _on_cursor_moved(self) -> None:
        document = self.document()
        previous = document.findBlockByNumber(self._cursor_block)
        self._cursor_block = self._edit.textCursor().blockNumber()
        for block in (previous, document.findBlockByNumber(self._cursor_block)):
            if block.isValid():
                self.rehighlightBlock(block)
