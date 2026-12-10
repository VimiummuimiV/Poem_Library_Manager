"""Places in the title and the text of a poem sheet: misspelled and found words, selecting, marking, replacing."""

from collections.abc import Callable
from typing import NamedTuple

from PyQt6.QtCore import QPoint, QRect, QSize
from PyQt6.QtGui import QColor, QTextCharFormat, QTextCursor
from PyQt6.QtWidgets import QTextEdit

from core.text.spelling import spell_checker
from themes.theme import theme_manager
from ui.library.rich_text import replace_range

TITLE_REGION = "title"
BODY_REGION = "body"


class Span(NamedTuple):
    """A place in a sheet: the title or the text, and the positions in it."""

    region: str
    start: int
    end: int


class Misspelling(NamedTuple):
    """A misspelled word: the part of the sheet it is in, where, and the word."""

    region: str
    start: int
    end: int
    word: str


class SheetMarksMixin:
    """The places of PoemSheet, which declares title_edit, body_edit and the two kinds of marks."""

    def misspellings(self) -> list[Misspelling]:
        """Return the misspelled words of the title and of the text, in reading order."""
        errors = []
        if not self.is_plain_text:
            title = self.title_edit.text()
            errors.extend(
                Misspelling(TITLE_REGION, start, end, title[start:end])
                for start, end in spell_checker.misspelled_spans(title)
            )
        body = self.body_edit.toPlainText()
        errors.extend(
            Misspelling(BODY_REGION, start, end, body[start:end])
            for start, end in self.body_edit.highlighter.misspelled_spans()
        )
        return errors

    def find_spans(self, find: Callable[[str], list[tuple[int, int]]]) -> list[Span]:
        """Return every place find reports in the title and in the text, in reading order."""
        return [Span(region, start, end) for region, text in self._text_parts() for start, end in find(text)]

    def current_span(self) -> Span:
        """The selection of the title when it has one, else the selection or the cursor of the text."""
        if self.title_edit.hasSelectedText():
            return Span(TITLE_REGION, self.title_edit.selectionStart(), self.title_edit.selectionEnd())
        cursor = self.body_edit.textCursor()
        return Span(BODY_REGION, cursor.selectionStart(), cursor.selectionEnd())

    def select_span(self, span: Span | Misspelling) -> None:
        """Select a place; only one of the title and the text keeps a selection."""
        if span.region == TITLE_REGION:
            cursor = self.body_edit.textCursor()
            cursor.clearSelection()
            self.body_edit.setTextCursor(cursor)
            self.title_edit.setSelection(span.start, span.end - span.start)
            return
        self.title_edit.deselect()
        self.body_edit.setTextCursor(self._body_cursor(span))

    def replace_span(self, span: Span | Misspelling, replacement: str) -> None:
        """Replace a place, keeping the formatting of the text."""
        if span.region == TITLE_REGION:
            text = self.title_edit.text()
            self.title_edit.setText(text[: span.start] + replacement + text[span.end :])
            return
        replace_range(self.body_edit.textCursor(), span.start, span.end, replacement)

    def current_rectangle(self) -> QRect:
        """Where the current place is on the sheet, for scrolling to it."""
        if self.title_edit.hasSelectedText():
            return QRect(self.title_edit.mapTo(self, QPoint()), self.title_edit.size())
        rectangle = self.body_edit.cursorRect()
        return QRect(self.body_edit.viewport().mapTo(self, rectangle.topLeft()), QSize(1, rectangle.height()))

    def mark_found(self, spans: list[Span]) -> None:
        """Mark the found places of the text; an empty list removes the marks."""
        tokens = theme_manager.tokens
        self._found_marks = [
            self._mark(span, QColor(tokens["found_bg"]), QColor(tokens["found_text"]))
            for span in spans
            if span.region == BODY_REGION
        ]
        self._show_marks()

    def highlight_error(self, error: Misspelling) -> None:
        """Mark one misspelled word and bring it into view."""
        if error.region == TITLE_REGION:
            self.clear_error_highlight()
            self.title_edit.setFocus()
            self.select_span(error)
            return
        background = QColor(theme_manager.tokens["spelling_error"]).lighter(170)
        self._error_mark = self._mark(error, background, QColor("#000000"))
        self._show_marks()
        self.title_edit.deselect()
        cursor = self._body_cursor(error)  # unselected, or the selection color would cover the mark
        cursor.setPosition(error.end)
        self.body_edit.setTextCursor(cursor)
        self.body_edit.ensureCursorVisible()

    def clear_error_highlight(self) -> None:
        """Remove the mark of the word being checked."""
        self._error_mark = None
        self._show_marks()

    def _text_parts(self) -> list[tuple[str, str]]:
        parts = [(BODY_REGION, self.body_edit.toPlainText())]
        if not self.is_plain_text:
            parts.insert(0, (TITLE_REGION, self.title_edit.text()))
        return parts

    def _body_cursor(self, span: Span | Misspelling) -> QTextCursor:
        cursor = self.body_edit.textCursor()
        cursor.setPosition(span.start)
        cursor.setPosition(span.end, QTextCursor.MoveMode.KeepAnchor)
        return cursor

    def show_changed_spans(
        self,
        spans: list[tuple[int, int]],
        background: QColor,
        current: int | None = None,
        current_background: QColor | None = None,
    ) -> None:
        """Mark the parts of the text a batch change replaced, the current one stronger and underlined."""
        self._changed_marks = []
        for number, (start, end) in enumerate(spans):
            if end > start:
                is_current = number == current and current_background is not None
                mark = self._mark(Span(BODY_REGION, start, end), current_background if is_current else background)
                mark.format.setFontUnderline(is_current)
                self._changed_marks.append(mark)
        self._show_marks()

    def _mark(
        self, span: Span | Misspelling, background: QColor, foreground: QColor | None = None
    ) -> QTextEdit.ExtraSelection:
        mark = QTextEdit.ExtraSelection()
        mark.cursor = self._body_cursor(span)
        mark.format = QTextCharFormat()
        mark.format.setBackground(background)
        if foreground is not None:
            mark.format.setForeground(foreground)
        return mark

    def _show_marks(self) -> None:
        error = [] if self._error_mark is None else [self._error_mark]
        self.body_edit.setExtraSelections(self._changed_marks + self._found_marks + error)
