"""The text of a poem sheet: grows with its content, checks spelling and fixes typing as you go."""
import math
import re
from functools import partial

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QAction, QFont, QKeySequence, QTextCharFormat, QTextCursor
from PyQt6.QtWidgets import QMenu, QTextEdit

from components.suggestion_loader import SuggestionLoader
from core.text.dashes import DASH
from core.text.punctuation import ELLIPSIS, comma_edits
from core.text.rich_edit import apply_to_text
from core.text.spelling import WORD_PATTERN, spell_checker
from settings.config import config
from ui.library.diacritic_inputs import apply_diacritic, is_diacritic_key
from ui.library.rich_text import replace_range
from ui.library.spell_highlighter import SpellHighlighter

_WORD_SEPARATORS = " .,!?:;…»”)\"\r"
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
        """Diacritic key and formatting hotkeys; autocorrection after a word is finished."""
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
        typed = event.text()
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
        """Spelling suggestions for the clicked word, then the usual editing actions."""
        menu = QMenu()
        self._add_spelling_actions(menu, self.cursorForPosition(event.pos()))
        has_selection = self.textCursor().hasSelection()
        for label, action, enabled in (
            ("Отменить", self.undo, self.document().isUndoAvailable()),
            ("Повторить", self.redo, self.document().isRedoAvailable()),
            (None, None, False),
            ("Вырезать", self.cut, has_selection),
            ("Копировать", self.copy, has_selection),
            ("Вставить", self.paste, self.canPaste()),
            ("Выделить всё", self.selectAll, True),
        ):
            if label is None:
                menu.addSeparator()
            else:
                menu.addAction(label, action).setEnabled(enabled)
        menu.exec(event.globalPos())
        self._suggestions.cancel()  # the menu is gone: a late answer is not for it

    def _add_spelling_actions(self, menu: QMenu, clicked: QTextCursor) -> None:
        if not config.get("spell_check"):
            return
        block, offset = clicked.block(), clicked.positionInBlock()
        match = next((found for found in WORD_PATTERN.finditer(block.text()) if found.start() <= offset <= found.end()), None)
        if match is None or spell_checker.is_correct(match.group()):
            return
        start, end = block.position() + match.start(), block.position() + match.end()
        word = match.group()
        shown: list[str] = []

        def add_suggestions(suggestions: list[str], before: QAction | None) -> None:
            for suggestion in suggestions:
                if suggestion in shown:
                    continue
                shown.append(suggestion)
                action = QAction(suggestion, menu)
                action.triggered.connect(partial(self._replace_word, start, end, suggestion))
                font = action.font()
                font.setBold(True)
                action.setFont(font)
                menu.insertAction(before, action)

        add_suggestions(spell_checker.quick_suggestions(word), None)
        status = menu.addAction("Подбираю варианты…")
        status.setEnabled(False)
        menu.addAction("Добавить в словарь", partial(self._accept_word, spell_checker.add_word, word))
        menu.addAction("Пропустить слово", partial(self._accept_word, spell_checker.ignore_word, word))
        menu.addSeparator()

        def show_found(found: list[str]) -> None:
            add_suggestions(found, status)
            if shown:
                status.setVisible(False)
            else:
                status.setText("Нет вариантов")

        self._suggestions.load(word, show_found)

    def _accept_word(self, accept, word: str) -> None:
        accept(word)
        self.highlighter.rehighlight()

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
        if separator == " " and config.get("live_dashes") and _TYPED_DASH.search(before):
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
