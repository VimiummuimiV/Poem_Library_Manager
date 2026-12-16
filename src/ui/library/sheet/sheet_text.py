"""The text of a poem sheet: laid out in pages, checks spelling and fixes typing as you go."""

import re
from collections.abc import Callable
from functools import partial

from PyQt6.QtCore import QPoint, QRect, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPainter, QTextBlock, QTextCharFormat, QTextCursor
from PyQt6.QtWidgets import QMenu, QTextEdit

from components.hotkeys import CONTROL, event_matches_modifier_key
from components.icon_button import load_icon
from components.shortcuts import add_shortcut_action
from components.suggestion_loader import SuggestionLoader
from core.text.capitalization import CAPITALIZE_PARAGRAPHS, should_capitalize
from core.text.cleanup import is_surplus_space, spaces_before_mark, tidy
from core.text.dashes import DASH
from core.text.homoglyphs import homoglyph_edits
from core.text.indentation import indent_edits, outdent_edits
from core.text.poem_text import detect_language
from core.text.punctuation import ELLIPSIS, mark_space_edits, space_needed_after_typing, typographic_quote
from core.text.rich_edit import Edit, apply_to_text
from core.storage.docx_layout import SheetRules
from core.text.spelling import WORD_SEPARATORS, spell_checker
from settings.config import config
from themes.theme import theme_manager
from ui.library.sheet.diacritic_inputs import DiacriticCycle, apply_diacritic, is_diacritic_key, may_correct
from ui.library.rich_text import replace_range
from ui.library.sheet.page_layout import PagedTextLayout, PageBreak
from ui.library.sheet.page_markers import PageMarkers
from ui.library.sheet.rounded_marks import paint_rounded, text_span_rects
from ui.library.sheet.sheet_breaks import SheetBreaksMixin
from ui.library.sheet.spell_highlighter import SpellHighlighter
from ui.library.sheet.spelling_menu import add_edit_actions, add_spelling_actions

_DASH_SEPARATORS = " \r"
_TYPED_DASH = re.compile(r"(?:^|[ \t])-$")
_DELETE_KEYS = (Qt.Key.Key_Backspace, Qt.Key.Key_Delete)
_ENTER_KEYS = (Qt.Key.Key_Return, Qt.Key.Key_Enter)


class SheetTextEdit(SheetBreaksMixin, QTextEdit):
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
        self._layout = PagedTextLayout(self.document())
        self.document().setDocumentLayout(self._layout)
        self._hint = ""
        self._mark_cursors: list[tuple[QTextCursor, QColor]] = []  # the places and colors Qt is told not to paint
        self._diacritic_cycle = DiacriticCycle()
        self.corrections_allowed = False  # a read-only text that still replaces letters, set by the sheet
        self._suggestions = SuggestionLoader(self)
        self.highlighter = SpellHighlighter(self)
        self._layout.documentSizeChanged.connect(lambda _size: self.height_changed.emit())
        self._page_breaks_allowed = True  # a plain text file cannot keep a page break
        self._markers = PageMarkers(self.viewport())
        self._markers.activated.connect(self.remove_page_break)
        # queued: the layout reports in the middle of an edit, and the buttons are made after it
        self._layout.breaks_changed.connect(self.show_page_markers, Qt.ConnectionType.QueuedConnection)

    @property
    def breaks(self) -> list[PageBreak]:
        """The pages that start by a break of the writer."""
        return self._layout.breaks

    @property
    def page_breaks_allowed(self) -> bool:
        """False for a text whose file cannot keep page breaks; it has no break key and no margin buttons."""
        return self._page_breaks_allowed

    @page_breaks_allowed.setter
    def page_breaks_allowed(self, allowed: bool) -> None:
        self._page_breaks_allowed = allowed
        self.show_page_markers()

    def setReadOnly(self, read_only: bool) -> None:
        """Lock or unlock typing; a locked text has no margin buttons."""
        super().setReadOnly(read_only)
        self.show_page_markers()

    @property
    def page_count(self) -> int:
        """How many pages the text takes."""
        return self._layout.pageCount()

    @property
    def title_rect(self) -> QRectF:
        """Where the title belongs on the first page; empty without a title."""
        return self._layout.title_rect

    @property
    def page_grid(self) -> tuple[int, int]:
        """The columns and the rows the pages take."""
        return self._layout.grid

    def page_origin(self, number: int) -> QPoint:
        """The top left corner of a page."""
        return self._layout.page_origin(number)

    def set_columns(self, columns: int) -> None:
        """Put this many pages in a row."""
        self._layout.set_columns(columns)

    def set_page_layout(self, rules: SheetRules, cell_width: int, cell_height: int) -> None:
        """Lay the text out in the pages of the rules, a page with its gaps being cell_width by cell_height pixels."""
        self._layout.set_page(rules, cell_width, cell_height)

    def set_title(self, title: tuple[str, QFont] | None) -> None:
        """Leave room over the text for a title of this text and font, None for none."""
        self._layout.set_title(title)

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
        first = self._layout.blockBoundingRect(self.document().begin()).toRect()
        painter = QPainter(self.viewport())
        painter.setPen(QColor(theme_manager.tokens["paper_muted"]))
        area = QRect(first.left(), first.top(), first.width(), self.viewport().height() - first.top())
        painter.drawText(area, Qt.TextFlag.TextWordWrap, self._hint)

    def _paint_backgrounds(self, clip: QRect) -> None:
        """Misspelled words of the blocks in clip, marks (found, changed, the checked word), then the selection."""
        tokens = theme_manager.tokens
        painter = QPainter(self.viewport())
        error_color = QColor(tokens["spelling_tint"])
        scrolled = self.verticalScrollBar().value()
        for block in self._layout.blocks_in(QRectF(clip).translated(0, scrolled)):
            for start, end in self.highlighter.error_spans(block):
                rects = text_span_rects(self, block.position() + start, block.position() + end)
                paint_rounded(painter, rects, error_color)
        for cursor, color in self._mark_cursors:
            paint_rounded(painter, text_span_rects(self, cursor.selectionStart(), cursor.selectionEnd()), color)
        cursor = self.textCursor()
        if cursor.hasSelection():
            rects = text_span_rects(self, cursor.selectionStart(), cursor.selectionEnd())
            paint_rounded(painter, rects, QColor(tokens["selection_bg"]))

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
        """Diacritic key, Tab, page break and formatting hotkeys; autocorrection after a word is finished."""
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
        if self._handle_break_keys(event):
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
        if typed.isalpha() and config.get("auto_comma_space") and not self.textCursor().hasSelection():
            if space_needed_after_typing(self._text_before_cursor(), typed):
                self.textCursor().insertText(" ")
        if event.key() in _ENTER_KEYS:
            self._edit_lines(partial(super().keyPressEvent, event))
        else:
            super().keyPressEvent(event)
        if typed.isalpha():
            self._capitalize_typed_letter()
        if event.key() in _DELETE_KEYS:
            self._keep_comma_space(forward=event.key() == Qt.Key.Key_Delete)
        elif typed and typed in WORD_SEPARATORS and not self._fix_ellipsis(typed):
            self._fix_typing(typed)

    def _handle_break_keys(self, event) -> bool:
        """Ctrl+Enter starts a page; Backspace at the start of a line that starts one takes the break; True when done."""
        modifiers = event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
        if event.key() in _ENTER_KEYS and modifiers == CONTROL:
            if self.page_breaks_allowed:
                self.insert_page_break()
                self._fix_typing("\r")
            return True
        return (
            event.key() == Qt.Key.Key_Backspace
            and modifiers == Qt.KeyboardModifier.NoModifier
            and self.remove_break_before_cursor()
        )

    def _edit_lines(self, edit: Callable[[], None]) -> None:
        """Run an edit that may break lines as one undo step; the lines it makes do not keep a break they copied."""
        first = self.document().findBlock(self.textCursor().selectionStart()).blockNumber()
        guard = self.textCursor()
        guard.beginEditBlock()
        edit()
        self.drop_copied_breaks(first)
        guard.endEditBlock()

    def insertFromMimeData(self, source):
        """Paste plain text, put right by the fixes chosen for typing."""
        if not source.hasText():
            super().insertFromMimeData(source)
            return
        text = source.text().replace("\r\n", "\n")
        if config.get("auto_comma_space"):
            text = apply_to_text(text, mark_space_edits)
        tidied = tidy(text, mixed_letters=config.get("fix_mixed_letters"), spaces=config.get("live_cleanup"))
        self._edit_lines(partial(self.insertPlainText, tidied))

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
        if self.page_breaks_allowed and not self.isReadOnly():
            menu.addSeparator()
            add_shortcut_action(
                menu,
                "Разрыв страницы",
                "Ctrl+Enter",
                self.insert_page_break,
                load_icon("line/page-break-line.svg"),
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
