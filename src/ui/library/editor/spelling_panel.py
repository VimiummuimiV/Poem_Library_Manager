"""The spelling pane: goes through the misspelled words of a sheet one by one and marks each one in the text."""

from collections.abc import Callable

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QVBoxLayout

from components.icon_button import IconButton
from components.suggestion_loader import SuggestionLoader
from components.toast import ToastKind, show_toast
from components.toggle_panel import TogglePanel
from core.text.spelling import spell_checker
from helpers.lifetime import is_alive
from ui.library.sheet.poem_sheet import PoemSheet
from ui.library.sheet.sheet_marks import Misspelling
from ui.library.sheet.spelling_menu import ADDED_NOTICE, IGNORED_NOTICE

_PANEL_WIDTH = 270


class SpellingPanel(TogglePanel, QFrame):
    """Replace, replace everywhere, skip, ignore everywhere or add to the dictionary; the next word follows."""

    reveal_requested = pyqtSignal(object)
    dictionary_changed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("spellingPanel")
        self.setFixedWidth(_PANEL_WIDTH)
        self._sheet: PoemSheet | None = None
        self._errors: list[Misspelling] = []
        self._position = 0

        self._counter_label = QLabel()
        self._counter_label.setObjectName("mutedLabel")
        close_button = IconButton("fill/close-fill.svg", "Закрыть (Esc)")
        self._word_label = QLabel()
        self._word_label.setObjectName("spellingWord")
        self._word_label.setWordWrap(True)
        self._replacement_edit = QLineEdit()
        self._replacement_edit.setPlaceholderText("Заменить на…")
        self._suggestions = QListWidget()
        self._done_label = QLabel("Ошибок нет")
        self._done_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._actions = (
            ("fill/check-fill.svg", "Заменить (Enter)", self._replace),
            ("fill/check-double-fill.svg", "Заменить везде в стихе", self._replace_all),
            ("line/skip-forward-line.svg", "Пропустить", self._skip),
            ("line/eye-off-line.svg", "Пропускать это слово всегда", self._ignore),
            ("fill/book-2-fill.svg", "Добавить в словарь", self._add_to_dictionary),
        )
        self._action_buttons = [IconButton(icon, tooltip) for icon, tooltip, _ in self._actions]

        header_layout = QHBoxLayout()
        header_layout.addWidget(self._counter_label, 1)
        header_layout.addWidget(close_button)
        actions_layout = QHBoxLayout()
        for button in self._action_buttons:
            actions_layout.addWidget(button)
        actions_layout.addStretch()
        main_layout = QVBoxLayout(self)
        main_layout.addLayout(header_layout)
        for widget in (self._word_label, self._replacement_edit, self._suggestions, self._done_label):
            main_layout.addWidget(widget)
        main_layout.insertLayout(main_layout.count() - 1, actions_layout)
        main_layout.setStretchFactor(self._suggestions, 1)
        self._loader = SuggestionLoader(self)
        self.hide()

        close_button.clicked.connect(self.close_panel)
        for button, (_, _, handler) in zip(self._action_buttons, self._actions):
            button.clicked.connect(handler)
        self._replacement_edit.returnPressed.connect(self._replace)
        self._suggestions.currentTextChanged.connect(self._replacement_edit.setText)
        self._suggestions.itemDoubleClicked.connect(lambda _item: self._replace())

    def is_open_for(self, sheet: PoemSheet) -> bool:
        """True when the pane is checking this sheet."""
        return self.isVisible() and sheet is self._sheet

    def open_panel(self, sheet: PoemSheet) -> None:
        """Begin with the first misspelled word of the sheet."""
        self.close_panel()
        self._sheet = sheet
        self._position = 0
        self.show()
        self.refresh()

    def close_panel(self) -> None:
        """Hide the pane and remove the mark from the text."""
        self._loader.cancel()
        if self._sheet is not None and is_alive(self._sheet.body_edit):  # a duplicate may be removed under the pane
            self._sheet.clear_error_highlight()
        self._sheet = None
        self.hide()

    def refresh(self) -> None:
        """Check the sheet again and show the word at the current position."""
        if self._sheet is None or not is_alive(self._sheet.body_edit):
            self.close_panel()
            return
        self._errors = self._sheet.refresh_errors()
        self._position = min(self._position, max(len(self._errors) - 1, 0))
        self._show_current()

    def _show_current(self) -> None:
        has_errors = bool(self._errors)
        for widget in (self._word_label, self._replacement_edit, self._suggestions, *self._action_buttons):
            widget.setVisible(has_errors)
        self._done_label.setVisible(not has_errors)
        if not has_errors:
            self._counter_label.setText("")
            self._sheet.clear_error_highlight()
            return
        error = self._errors[self._position]
        self._counter_label.setText(f"{self._position + 1} / {len(self._errors)}")
        self._word_label.setText(error.word)
        self._suggestions.clear()
        self._replacement_edit.clear()
        self._loader.load(error.word, lambda found, _last: self._add_suggestions(found))
        self._sheet.highlight_error(error)
        self.reveal_requested.emit(self._sheet)
        self._replacement_edit.setFocus()

    def _add_suggestions(self, suggestions: list[str]) -> None:
        """Add the suggestions that are not listed yet; the first one fills the replacement when it is empty."""
        listed = {self._suggestions.item(row).text() for row in range(self._suggestions.count())}
        for suggestion in suggestions:
            if suggestion not in listed:
                self._suggestions.addItem(suggestion)
        if self._suggestions.count() and self._suggestions.currentRow() < 0:
            self._suggestions.setCurrentRow(0)

    def _replace(self) -> None:
        replacement = self._replacement_edit.text().strip()
        if replacement and self._errors:
            self._sheet.replace_span(self._errors[self._position], replacement)
            self.refresh()

    def _replace_all(self) -> None:
        replacement = self._replacement_edit.text().strip()
        if not replacement or not self._errors:
            return
        word = self._errors[self._position].word.casefold()
        # from the end, so that the places of the earlier ones stay right
        for error in reversed([error for error in self._errors if error.word.casefold() == word]):
            self._sheet.replace_span(error, replacement)
        self.refresh()

    def _skip(self) -> None:
        if self._errors:
            self._position = (self._position + 1) % len(self._errors)
            self._show_current()

    def _ignore(self) -> None:
        self._accept_word(spell_checker.ignore_word, IGNORED_NOTICE)

    def _add_to_dictionary(self) -> None:
        self._accept_word(spell_checker.add_word, ADDED_NOTICE)

    def _accept_word(self, accept: Callable[[str], None], notice: str) -> None:
        if self._errors:
            word = self._errors[self._position].word
            accept(word)
            self.dictionary_changed.emit()
            self.refresh()
            show_toast(self, notice.format(word=word), ToastKind.SUCCESS)
