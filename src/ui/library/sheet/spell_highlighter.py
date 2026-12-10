"""Display-only parts of a sheet: the places of unknown words (painted by the text) and readable colored text."""

from PyQt6.QtGui import QColor, QSyntaxHighlighter, QTextBlock, QTextBlockUserData, QTextCharFormat, QTextFormat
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


class _ErrorSpans(QTextBlockUserData):
    """The misspelled words of one line, kept with it."""

    def __init__(self, spans: list[tuple[int, int]]):
        super().__init__()
        self.spans = spans


class SpellHighlighter(QSyntaxHighlighter):
    """Finds misspelled words (not the one being typed) for the text to paint; never changes the document itself."""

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
        spans = marked_spans(text, typing_end)
        if spans != self.error_spans(self.currentBlock()):
            self._edit.viewport().update()  # the text paints the marks, so Qt does not see a format change
        self.setCurrentBlockUserData(_ErrorSpans(spans))

    @staticmethod
    def error_spans(block: QTextBlock) -> list[tuple[int, int]]:
        """The misspelled words found in a line."""
        data = block.userData()
        return data.spans if isinstance(data, _ErrorSpans) else []

    def misspelled_spans(self) -> list[tuple[int, int]]:
        """Return the marks already found for the document, including the word under the cursor."""
        if not config.get("spell_check") or not spell_checker.is_ready:
            return spell_checker.misspelled_spans(self._edit.toPlainText())

        spans = []
        current_block = self._edit.textCursor().block()
        block = self.document().begin()
        while block.isValid():
            found = (
                spell_checker.misspelled_spans(block.text())
                if block == current_block
                else self.error_spans(block)
            )
            spans.extend((block.position() + start, block.position() + end) for start, end in found)
            block = block.next()
        return spans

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
