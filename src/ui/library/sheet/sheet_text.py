"""The text of a poem sheet: laid out in pages, checks spelling and fixes typing as you go."""

import math
import re
from collections.abc import Callable

from PyQt6.QtCore import QRect, QSizeF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPainter, QTextBlock, QTextCharFormat, QTextCursor
from PyQt6.QtWidgets import QMenu, QTextEdit

from components.hotkeys import CONTROL, event_matches_modifier_key
from components.suggestion_loader import SuggestionLoader
from core.text.capitalization import CAPITALIZE_PARAGRAPHS, should_capitalize
from core.text.cleanup import is_surplus_space, spaces_before_mark, tidy
from core.text.dashes import DASH
from core.text.homoglyphs import homoglyph_edits
from core.text.indentation import indent_edits, outdent_edits
from core.text.poem_text import detect_language
from core.text.punctuation import ELLIPSIS, comma_edits, typographic_quote
from core.text.rich_edit import Edit, apply_to_text
from core.text.spelling import WORD_SEPARATORS, spell_checker
from settings.config import config
from themes.theme import theme_manager
from ui.library.sheet.diacritic_inputs import DiacriticCycle, apply_diacritic, is_diacritic_key, may_correct
from ui.library.rich_text import replace_range
from ui.library.sheet.rounded_marks import paint_rounded, text_span_rects
from ui.library.sheet.spell_highlighter import SpellHighlighter
from ui.library.sheet.spelling_menu import add_edit_actions, add_spelling_actions

_DASH_SEPARATORS = " \r"
_TYPED_DASH = re.compile(r"(?:^|[ \t])-$")
_DELETE_KEYS = (Qt.Key.Key_Backspace, Qt.Key.Key_Delete)


class SheetTextEdit(QTextEdit):
    """A borderless text edit laid out in pages as tall as its text; the view around it does the scrolling."""

    focused = pyqtSignal()
    height_changed = pyqtSignal()
    word_accepted = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("sheetText")
        self.setAcceptRichText(False)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._cell_height = 0  # a page and the gap under it; 0 until the page layout is set
        self._frame_margins = (0, 0, 0, 0)  # left, top, right, bottom of the text frame
        self._pages = 1
        self._hint = ""
        self._mark_cursors: list[tuple[QTextCursor, QColor]] = []  # the places and colors Qt is told not to paint
        self._diacritic_cycle = DiacriticCycle()
        self.corrections_allowed = False  # a read-only text that still replaces letters, set by the sheet
        self._suggestions = SuggestionLoader(self)
        self.highlighter = SpellHighlighter(self)
        self.document().documentLayout().documentSizeChanged.connect(self._fit_height)

    @property
    def page_count(self) -> int:
        """How many pages the text takes."""
        if not self._cell_height:
            return 1
        return max(1, math.ceil(self.document().size().height() / self._cell_height))

    def set_page_layout(self, page_height: int, gap: int, margins: tuple[int, int, int, int]) -> None:
        """Lay the text out in pages: the page margins are left, top, right, bottom; the gap lies under every page."""
        left, top, right, bottom = margins
        self._cell_height = page_height + gap
        self._frame_margins = (left, top, right, bottom + gap)
        self._apply_page_layout()

    def set_hint(self, text: str) -> None:
        """Show a hint at the first line while the text is empty (the placeholder of Qt ignores the page margins)."""
        self._hint = text
        self.viewport().update()

    def setExtraSelections(self, selections):
        """Paint the backgrounds of the marks rounded; Qt gets them transparent, which still hides a highlight under them."""
        self._mark_cursors = []
        shown = []
        for mark in selections:
            shown_mark = QTextEdit.ExtraSelection()  # the caller keeps its own marks, so a copy is changed
            shown_mark.cursor = QTextCursor(mark.cursor)
            shown_mark.format = QTextCharFormat(mark.format)
            if mark.format.hasProperty(QTextCharFormat.Property.BackgroundBrush):
                self._mark_cursors.append((shown_mark.cursor, mark.format.background().color()))
                shown_mark.format.setBackground(QColor(Qt.GlobalColor.transparent))
            shown.append(shown_mark)
        super().setExtraSelections(shown)
        self.viewport().update()

    def paintEvent(self, event):
        """Paint the rounded backgrounds under the text, then the text; draw the hint of an empty text."""
        self._paint_backgrounds(event.rect())
        super().paintEvent(event)
        if not self._hint or not self.document().isEmpty():
            return
        left, top, right, _ = self._frame_margins
        painter = QPainter(self.viewport())
        painter.setPen(QColor(theme_manager.tokens["paper_muted"]))
        area = QRect(left, top, self.viewport().width() - left - right, self.viewport().height() - top)
        painter.drawText(area, Qt.TextFlag.TextWordWrap, self._hint)

    def _paint_backgrounds(self, clip: QRect) -> None:
        """Misspelled words of the blocks in clip, marks (found, changed, the checked word), then the selection."""
        tokens = theme_manager.tokens
        painter = QPainter(self.viewport())
        error_color = QColor(tokens["spelling_tint"])
        layout = self.document().documentLayout()
        scrolled = self.verticalScrollBar().value()
        block = self.document().begin()
        while block.isValid():
            bounds = layout.blockBoundingRect(block).translated(0, -scrolled)
            if bounds.top() > clip.bottom():
                break
            if bounds.bottom() < clip.top():
                block = block.next()
                continue
            for start, end in self.highlighter.error_spans(block):
                rects = text_span_rects(self, block.position() + start, block.position() + end)
                paint_rounded(painter, rects, error_color)
            block = block.next()
        for cursor, color in self._mark_cursors:
            paint_rounded(painter, text_span_rects(self, cursor.selectionStart(), cursor.selectionEnd()), color)
        cursor = self.textCursor()
        if cursor.hasSelection():
            rects = text_span_rects(self, cursor.selectionStart(), cursor.selectionEnd())
            paint_rounded(painter, rects, QColor(tokens["selection_bg"]))

    def clear(self) -> None:
        """Clear the text; Qt gives the document its default margins back, so the page layout is set again."""
        super().clear()
        self._apply_page_layout()

    def resizeEvent(self, event):
        """A new width makes Qt lay the text out as one endless page again, so the pages are set again."""
        super().resizeEvent(event)
        self._apply_page_layout()

    def toggle_bold(self) -> None:
        """Switch bold for the selection or the text typed next."""
        text_format = QTextCharFormat()
        text_format.setFontWeight(
            QFont.Weight.Normal if self.fontWeight() >= QFont.Weight.DemiBold else QFont.Weight.Bold
        )
        self.mergeCurrentCharFormat(text_format)

    def toggle_italic(self) -> None:
        """Switch italic."""
        self.setFontItalic(not self.fontItalic())

    def toggle_underline(self) -> None:
        """Switch underline."""
        self.setFontUnderline(not self.fontUnderline())

    def focusInEvent(self, event):
        """Tell the editor which sheet the toolbar acts on."""
        super().focusInEvent(event)
        self.focused.emit()

    def focusOutEvent(self, event):
        """Underline the last typed word too."""
        super().focusOutEvent(event)
        self.highlighter.rehighlightBlock(self.textCursor().block())

    def keyPressEvent(self, event):
        """Diacritic key, Tab and formatting hotkeys; autocorrection after a word is finished."""
        if is_diacritic_key(event) and may_correct(self):
            apply_diacritic(self, self._diacritic_cycle)
            return
        self._diacritic_cycle.reset()
        if self.isReadOnly():
            super().keyPressEvent(event)
            return
        for key, toggle in (
            (Qt.Key.Key_B, self.toggle_bold),
            (Qt.Key.Key_I, self.toggle_italic),
            (Qt.Key.Key_U, self.toggle_underline),
        ):
            if event_matches_modifier_key(event, key, CONTROL):
                toggle()
                return
        if event.key() == Qt.Key.Key_Backtab:
            self._move_lines(outdent_edits)
            return
        # without a selection Tab types a tab; with one it would replace the selected text, so the lines move instead
        if event.key() == Qt.Key.Key_Tab and self.textCursor().hasSelection():
            self._move_lines(indent_edits)
            return
        typed = event.text()
        if config.get("live_cleanup") and typed and not self.textCursor().hasSelection():
            before = self._text_before_cursor()
            if is_surplus_space(before, typed):
                return
            for _ in range(spaces_before_mark(before, typed)):
                self.textCursor().deletePreviousChar()
        if typed == '"' and config.get("live_quotes") and not self.textCursor().hasSelection():
            self._type_quote()
            return
        if typed.isalpha() and config.get("auto_comma_space") and self._text_before_cursor().endswith(","):
            if not self.textCursor().hasSelection():
                self.textCursor().insertText(" ")
        had_selection = self.textCursor().hasSelection()
        super().keyPressEvent(event)
        if typed.isalpha() and not had_selection:
            self._capitalize_typed_letter()
        if event.key() in _DELETE_KEYS:
            self._keep_comma_space(forward=event.key() == Qt.Key.Key_Delete)
        elif typed and typed in WORD_SEPARATORS and not self._fix_ellipsis(typed):
            self._fix_typing(typed)

    def insertFromMimeData(self, source):
        """Paste plain text, put right by the fixes chosen for typing."""
        if not source.hasText():
            super().insertFromMimeData(source)
            return
        text = source.text().replace("\r\n", "\n")
        if config.get("auto_comma_space"):
            text = apply_to_text(text, comma_edits)
        self.insertPlainText(
            tidy(text, mixed_letters=config.get("fix_mixed_letters"), spaces=config.get("live_cleanup"))
        )

    def contextMenuEvent(self, event):
        """Replacements for the selected letter or the clicked word, then the usual editing actions."""
        menu = QMenu()
        block, first, last = self._selected_range(self.cursorForPosition(event.pos()))
        if may_correct(self):
            add_spelling_actions(
                menu,
                self._suggestions,
                block.text(),
                first,
                last,
                lambda start, end, text: self._replace_word(block.position() + start, block.position() + end, text),
                self._on_word_accepted,
            )
        add_edit_actions(
            menu,
            self,
            self.document().isUndoAvailable(),
            self.document().isRedoAvailable(),
            self.textCursor().hasSelection(),
            self.canPaste(),
        )
        menu.exec(event.globalPos())
        self._suggestions.cancel()  # the menu is gone: a late answer is not for it

    def _selected_range(self, clicked: QTextCursor) -> tuple[QTextBlock, int, int]:
        """Return the line and the range in it of the selection when it lies in one line, else of the click."""
        cursor = self.textCursor()
        block = self.document().findBlock(cursor.selectionStart())
        if cursor.hasSelection() and cursor.selectionEnd() <= block.position() + block.length() - 1:
            return block, cursor.selectionStart() - block.position(), cursor.selectionEnd() - block.position()
        return clicked.block(), clicked.positionInBlock(), clicked.positionInBlock()

    def _type_quote(self) -> None:
        """Type the quote of the chosen style instead of the straight one; a closing one finishes the word before it."""
        style = config.get("quote_style")
        cyrillic = style == "auto" and detect_language(self.toPlainText()) == "Cyrillic"
        quote = typographic_quote(self._text_before_cursor(), style, cyrillic)
        cursor = self.textCursor()
        cursor.insertText(quote)
        self.setTextCursor(cursor)
        if quote in WORD_SEPARATORS:
            self._fix_typing(quote)

    def _move_lines(self, find_edits: Callable[[str, int, int], list[Edit]]) -> None:
        """Indent or outdent the lines of the selection as one undo step; the selection stays on them."""
        selection = self.textCursor()
        first, text = selection.selectionStart(), self.toPlainText()
        keeps_start = selection.hasSelection() and (first == 0 or text[first - 1] == "\n")
        writer = QTextCursor(self.document())
        writer.beginEditBlock()
        for start, end, replacement in reversed(find_edits(text, first, selection.selectionEnd())):
            writer.setPosition(start)
            writer.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
            writer.insertText(replacement)
        writer.endEditBlock()
        if keeps_start:  # a tab typed before the first selected line belongs to the selection
            moved = self.textCursor()
            anchor, position = moved.anchor(), moved.position()
            moved.setPosition(first if anchor <= position else anchor)
            moved.setPosition(position if anchor <= position else first, QTextCursor.MoveMode.KeepAnchor)
            self.setTextCursor(moved)

    def _on_word_accepted(self, notice: str) -> None:
        self.highlighter.rehighlight()
        self.word_accepted.emit(notice)

    def _replace_word(self, start: int, end: int, replacement: str) -> None:
        cursor = QTextCursor(self.document())
        replace_range(cursor, start, end, replacement)

    def _text_before_cursor(self) -> str:
        cursor = self.textCursor()
        return cursor.block().text()[: cursor.positionInBlock()]

    def _keep_comma_space(self, *, forward: bool) -> None:
        """Put back the space between a comma and a word after it was deleted."""
        if not config.get("auto_comma_space"):
            return
        cursor = self.textCursor()
        after = cursor.block().text()[cursor.positionInBlock() :]
        if not self._text_before_cursor().endswith(",") or not after[:1].isalpha():
            return
        cursor.joinPreviousEditBlock()
        cursor.insertText(" ")
        cursor.endEditBlock()
        if not forward:
            # leave the cursor at the comma, so the next Backspace removes the comma
            cursor.movePosition(QTextCursor.MoveOperation.Left)
        self.setTextCursor(cursor)

    def _capitalize_typed_letter(self) -> None:
        """Capitalize a newly typed letter at a sentence, paragraph or verse line start."""
        cursor = self.textCursor()
        block = cursor.block()
        position = cursor.positionInBlock()
        if position < 1:
            return
        before = block.text()[: position - 1]
        paragraph_start = not before.strip() and "\u2028" not in before
        line_start = "\u2028" in before and not before.rsplit("\u2028", 1)[-1].strip()
        previous_paragraph = self._previous_paragraph_text(block) if paragraph_start else None
        if not should_capitalize(
            before,
            previous_paragraph,
            config.get("capitalization_mode", CAPITALIZE_PARAGRAPHS),
            paragraph_start=paragraph_start,
            line_start=line_start,
        ):
            return
        letter = block.text()[position - 1]
        capital = letter.upper()
        if capital != letter:
            self._replace_word(cursor.position() - 1, cursor.position(), capital)

    @staticmethod
    def _previous_paragraph_text(block: QTextBlock) -> str | None:
        """Return the nearest non-empty paragraph before block, or None at the start of the document."""
        previous = block.previous()
        while previous.isValid():
            text = previous.text()
            if text.strip():
                return text
            previous = previous.previous()
        return None

    def _fix_ellipsis(self, typed: str) -> bool:
        """Turn the third typed dot into the ellipsis character; True when it did."""
        if typed != "." or not config.get("live_ellipsis") or not self._text_before_cursor().endswith("..."):
            return False
        position = self.textCursor().position()
        self._replace_word(position - 3, position, ELLIPSIS)
        return True

    def _fix_typing(self, separator: str) -> None:
        position = self.textCursor().position() - 1
        block = self.document().findBlock(position)
        before = block.text()[: position - block.position()]
        if separator in _DASH_SEPARATORS and config.get("live_dashes") and _TYPED_DASH.search(before):
            self._replace_word(position - 1, position, DASH)
            return
        if config.get("fix_mixed_letters"):
            for start, end, replacement in homoglyph_edits(before):
                self._replace_word(block.position() + start, block.position() + end, replacement)
            before = block.text()[: position - block.position()]
        if not config.get("autocorrect"):
            return
        correction = spell_checker.autocorrection_before(before)
        if correction:
            start, end, replacement = correction
            self._replace_word(block.position() + start, block.position() + end, replacement)

    def _apply_page_layout(self) -> None:
        if not self._cell_height:
            return
        document = self.document()
        frame = document.rootFrame()
        frame_format = frame.frameFormat()
        left, top, right, bottom = self._frame_margins
        current = (
            frame_format.leftMargin(),
            frame_format.topMargin(),
            frame_format.rightMargin(),
            frame_format.bottomMargin(),
        )
        if current != self._frame_margins:
            frame_format.setLeftMargin(left)
            frame_format.setTopMargin(top)
            frame_format.setRightMargin(right)
            frame_format.setBottomMargin(bottom)
            frame.setFrameFormat(frame_format)
        page = QSizeF(self.viewport().width(), self._cell_height)
        if document.pageSize() != page:
            document.setPageSize(page)

    def _fit_height(self, _size) -> None:
        if self.page_count != self._pages:
            self._pages = self.page_count
            self.height_changed.emit()
