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
_GAP_ALPHA = 130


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


class ChangeColors(NamedTuple):
    """The colors of the marks of one kind of change: the whole word, the word under the cursor, the characters that
    differ in it, and the line it stands on.
    """

    word: QColor
    current: QColor
    character: QColor
    line: QColor


class ChangeMark(NamedTuple):
    """A place of the text that a change touches, with the colors of its kind (added, removed or changed)."""

    start: int
    end: int
    colors: ChangeColors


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
        self.found_marks = [
            self._mark(span, QColor(tokens["found_bg"]), QColor(tokens["found_text"]))
            for span in spans
            if span.region == BODY_REGION
        ]
        self.show_marks()

    def highlight_error(self, error: Misspelling) -> None:
        """Mark one misspelled word and bring it into view."""
        if error.region == TITLE_REGION:
            self.clear_error_highlight()
            self.title_edit.setFocus()
            self.select_span(error)
            return
        background = QColor(theme_manager.tokens["spelling_error"]).lighter(170)
        self.error_mark = self._mark(error, background, QColor("#000000"))
        self.show_marks()
        self.title_edit.deselect()
        cursor = self._body_cursor(error)  # unselected, or the selection color would cover the mark
        cursor.setPosition(error.end)
        self.body_edit.setTextCursor(cursor)
        self.body_edit.ensureCursorVisible()

    def clear_error_highlight(self) -> None:
        """Remove the mark of the word being checked."""
        self.error_mark = None
        self.show_marks()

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
        spans: list[ChangeMark],
        characters: list[ChangeMark],
        current: int | None = None,
    ) -> None:
        """Mark what a change replaced: a band on every line it touches, the words (the current one stronger and
        underlined) and, strongest of all, the characters that differ. A place with nothing in it, where the other text
        has something, is shown by a wavy underline under the characters next to it.
        """
        text = self.body_edit.toPlainText()
        lines, words, fine, gaps = [], [], [], []
        for number, (start, end, colors) in enumerate(spans):
            lines.append(self._line_band(min(start, len(text)), colors.line))
            if end > start:
                is_current = number == current
                mark = self._mark(self._clamped(start, end, text), colors.current if is_current else colors.word)
                mark.format.setFontUnderline(is_current)
                words.append(mark)
        for start, end, colors in characters:
            if end > start:
                mark = self._mark(self._clamped(start, end, text), colors.character)
                mark.format.setFontUnderline(not text[start:end].strip())  # a space is hard to see without a line
                fine.append(mark)
            else:
                gaps.extend(self._gap_marks(min(start, len(text)), text, colors.character))
        self.changed_marks = lines + words + fine + gaps
        self.show_marks()

    def clear_changed_spans(self) -> None:
        """Remove the marks of changes."""
        self.changed_marks = []
        self.show_marks()

    @staticmethod
    def _clamped(start: int, end: int, text: str) -> Span:
        """A span of the text; what lies outside it, as spans of a previous text may, is cut off."""
        return Span(BODY_REGION, min(start, len(text)), min(end, len(text)))

    def _line_band(self, position: int, color: QColor) -> QTextEdit.ExtraSelection:
        """A tint under the whole line, to find a changed line at a glance."""
        band = QTextEdit.ExtraSelection()
        band.cursor = QTextCursor(self.body_edit.document().findBlock(position))
        band.cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
        band.format = QTextCharFormat()
        band.format.setBackground(color)
        return band

    def _gap_marks(self, position: int, text: str, color: QColor) -> list[QTextEdit.ExtraSelection]:
        """Tint and underline with a wave the characters beside the place where the other text has something."""
        tint = QColor(color)
        tint.setAlpha(_GAP_ALPHA)
        marks = []
        for first in (position - 1, position):
            if 0 <= first < len(text) and text[first] != "\n":
                mark = self._mark(Span(BODY_REGION, first, first + 1), tint)
                mark.format.setUnderlineStyle(QTextCharFormat.UnderlineStyle.WaveUnderline)
                mark.format.setUnderlineColor(color)
                marks.append(mark)
        return marks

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

    def show_marks(self) -> None:
        error = [] if self.error_mark is None else [self.error_mark]
        self.body_edit.setExtraSelections(self.changed_marks + self.found_marks + error)
