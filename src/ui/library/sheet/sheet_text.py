"""The text of a poem sheet: grows with its content, checks spelling and fixes typing as you go."""
import math
import re
from collections.abc import Callable

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QFont, QKeySequence, QTextBlock, QTextCharFormat, QTextCursor
from PyQt6.QtWidgets import QMenu, QTextEdit

from components.suggestion_loader import SuggestionLoader
from core.text.dashes import DASH
from core.text.indentation import indent_edits, outdent_edits
from core.text.poem_text import detect_language
from core.text.punctuation import ELLIPSIS, comma_edits, typographic_quote
from core.text.rich_edit import Edit, apply_to_text
from core.text.spelling import WORD_PATTERN, spell_checker
from settings.config import config
from ui.library.sheet.diacritic_inputs import apply_diacritic, is_diacritic_key
from ui.library.rich_text import replace_range
from ui.library.sheet.spell_highlighter import SpellHighlighter
from ui.library.sheet.spelling_menu import add_edit_actions, add_spelling_actions

_WORD_SEPARATORS = " .,!?:;…»”)\"\r"
_DASH_SEPARATORS = " \r"
_TYPED_DASH = re.compile(r"(?:^|[ \t])-$")
_MINIMUM_HEIGHT = 200
_DELETE_KEYS = (Qt.Key.Key_Backspace, Qt.Key.Key_Delete)


class SheetTextEdit(QTextEdit):
    """A borderless text edit as tall as its text; the view around it does the scrolling."""

    focused = pyqtSignal()
    height_changed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("sheetText")
        self.setAcceptRichText(False)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFixedHeight(_MINIMUM_HEIGHT)
        self._suggestions = SuggestionLoader(self)
        self.highlighter = SpellHighlighter(self)
        self.document().documentLayout().documentSizeChanged.connect(self._fit_height)

    def toggle_bold(self) -> None:
        """Switch bold for the selection or the text typed next."""
        text_format = QTextCharFormat()
        text_format.setFontWeight(QFont.Weight.Normal if self.fontWeight() >= QFont.Weight.DemiBold else QFont.Weight.Bold)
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
        if self.isReadOnly():
            super().keyPressEvent(event)
            return
        if is_diacritic_key(event):
            apply_diacritic(self)
            return
        for key, toggle in (
            (QKeySequence.StandardKey.Bold, self.toggle_bold),
            (QKeySequence.StandardKey.Italic, self.toggle_italic),
            (QKeySequence.StandardKey.Underline, self.toggle_underline),
        ):
            if event.matches(key):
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
        if typed == '"' and config.get("live_quotes") and not self.textCursor().hasSelection():
            self._type_quote()
            return
        if typed.isalpha() and config.get("auto_comma_space") and self._text_before_cursor().endswith(","):
            if not self.textCursor().hasSelection():
                self.textCursor().insertText(" ")
        super().keyPressEvent(event)
        if event.key() in _DELETE_KEYS:
            self._keep_comma_space(forward=event.key() == Qt.Key.Key_Delete)
        elif typed and typed in _WORD_SEPARATORS and not self._fix_ellipsis(typed):
            self._fix_typing(typed)

    def insertFromMimeData(self, source):
        """Paste plain text, with the spaces after commas."""
        if source.hasText() and config.get("auto_comma_space"):
            self.insertPlainText(apply_to_text(source.text(), comma_edits))
        else:
            super().insertFromMimeData(source)

    def contextMenuEvent(self, event):
        """Replacements for the selected letter or the clicked word, then the usual editing actions."""
        menu = QMenu()
        block, first, last = self._selected_range(self.cursorForPosition(event.pos()))
        add_spelling_actions(
            menu, self._suggestions, block.text(), first, last,
            lambda start, end, text: self._replace_word(block.position() + start, block.position() + end, text),
            self.highlighter.rehighlight,
        )
        add_edit_actions(
            menu, self, self.document().isUndoAvailable(), self.document().isRedoAvailable(),
            self.textCursor().hasSelection(), self.canPaste(),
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
        if quote in _WORD_SEPARATORS:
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
        after = cursor.block().text()[cursor.positionInBlock():]
        if not self._text_before_cursor().endswith(",") or not after[:1].isalpha():
            return
        cursor.joinPreviousEditBlock()
        cursor.insertText(" ")
        cursor.endEditBlock()
        if not forward:
            # leave the cursor at the comma, so the next Backspace removes the comma
            cursor.movePosition(QTextCursor.MoveOperation.Left)
        self.setTextCursor(cursor)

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
        if not config.get("autocorrect"):
            return
        match = next((found for found in WORD_PATTERN.finditer(before) if found.end() == len(before)), None)
        if match is None:
            return
        correction = spell_checker.autocorrection(match.group())
        if correction:
            self._replace_word(block.position() + match.start(), position, correction)

    def _fit_height(self, size) -> None:
        height = max(_MINIMUM_HEIGHT, math.ceil(size.height()) + 2 * self.frameWidth())
        if height != self.height():
            self.setFixedHeight(height)
            self.height_changed.emit()
