"""Find, or find and replace, in the open poem; replace in every poem of the library."""

from PyQt6.QtCore import QSignalBlocker, Qt, pyqtSignal
from PyQt6.QtWidgets import QCheckBox, QFrame, QGridLayout, QLabel, QLineEdit, QPushButton

from components.auto_repeat import repeat_while_held
from components.icon_button import IconButton
from components.smart_search_button import SmartSearchButton
from components.toggle_panel import TogglePanel
from core.text.find_replace import find_matches, replace_finder
from core.text.rich_edit import apply_to_text
from core.text.search import find_smart_matches
from helpers.lifetime import is_alive
from themes.theme import theme_manager
from ui.library.sheet.poem_sheet import PoemSheet
from ui.library.rich_text import replace_in_edit
from ui.library.sheet.sheet_marks import BODY_REGION, TITLE_REGION, Span


def _place(region: str, position: int) -> tuple[bool, int]:
    """Reading order: the title before the text."""
    return region == BODY_REGION, position


class FindBar(TogglePanel, QFrame):
    """One field to find with, a second row to replace with; works on the sheet returned by current_sheet."""

    replace_everywhere_requested = pyqtSignal(str, str, bool, bool)
    reveal_requested = pyqtSignal(object)

    def __init__(self, current_sheet, parent=None):
        super().__init__(parent)
        self._current_sheet = current_sheet
        self._marked_sheet: PoemSheet | None = None
        self._replacing = False
        self._find_edit = QLineEdit()
        self._find_edit.setPlaceholderText("Найти")
        self._replace_edit = QLineEdit()
        self._replace_edit.setPlaceholderText("Заменить на")
        self._smart_button = SmartSearchButton()
        self._case_box = QCheckBox("Учитывать регистр")
        self._word_box = QCheckBox("Слово целиком")
        self._result_label = QLabel()
        self._result_label.setObjectName("mutedLabel")
        previous_button = IconButton("line/arrow-up-s-line.svg", "Предыдущее (Shift+Enter)")
        next_button = IconButton("line/arrow-down-s-line.svg", "Следующее (Enter)")
        close_button = IconButton("line/close-line.svg", "Закрыть (Esc)")
        replace_button = QPushButton("Заменить")
        replace_all_button = QPushButton("Заменить всё")
        everywhere_button = QPushButton("Заменить во всех файлах…")
        self._replace_widgets = (self._replace_edit, replace_button, replace_all_button, everywhere_button)

        main_layout = QGridLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.addWidget(self._find_edit, 0, 0)
        main_layout.addWidget(previous_button, 0, 1)
        main_layout.addWidget(next_button, 0, 2)
        main_layout.addWidget(self._smart_button, 0, 3)
        main_layout.addWidget(self._case_box, 0, 4)
        main_layout.addWidget(self._word_box, 0, 5)
        main_layout.addWidget(self._result_label, 0, 6)
        main_layout.addWidget(close_button, 0, 7)
        main_layout.addWidget(self._replace_edit, 1, 0)
        main_layout.addWidget(replace_button, 1, 1, 1, 4)
        main_layout.addWidget(replace_all_button, 1, 5)
        main_layout.addWidget(everywhere_button, 1, 6, 1, 2)
        main_layout.setColumnStretch(0, 1)
        self.hide()

        self._find_edit.textChanged.connect(self._search_from_here)
        self._case_box.toggled.connect(self._search_from_here)
        self._word_box.toggled.connect(self._search_from_here)
        self._smart_button.toggled.connect(self._on_smart_toggled)
        theme_manager.theme_changed.connect(self.refresh)
        previous_button.clicked.connect(lambda: self.find(forward=False))
        next_button.clicked.connect(lambda: self.find(forward=True))
        close_button.clicked.connect(self.hide)
        repeat_while_held(previous_button, next_button)
        replace_button.clicked.connect(self._replace_current)
        replace_all_button.clicked.connect(self._replace_all)
        everywhere_button.clicked.connect(self._replace_everywhere)

    def close_panel(self) -> None:
        """Hide the bar."""
        self.hide()

    def is_open_for(self, selected: str, replacing: bool) -> bool:
        """True when the bar is shown in this mode; the key of the other mode switches it."""
        return self.isVisible() and replacing == self._replacing

    def open_panel(self, selected: str, replacing: bool) -> None:
        """Show the bar, with or without the replace row, searching for the selected text."""
        self._replacing = replacing
        for widget in self._replace_widgets:
            widget.setVisible(replacing)
        self._smart_button.setVisible(not replacing)  # a replacement must hit exactly what was typed
        self._update_case_box()
        if selected and "\n" not in selected:
            with QSignalBlocker(self._find_edit):
                self._find_edit.setText(selected)
        self.show()
        self._find_edit.setFocus()
        self._find_edit.selectAll()
        self._search_from_here()

    def keyPressEvent(self, event):
        """Enter finds the next or previous match, Esc closes."""
        if event.key() == Qt.Key.Key_Escape:
            self.hide()
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.find(forward=not event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        else:
            super().keyPressEvent(event)

    def showEvent(self, event):
        """Mark the matches again."""
        super().showEvent(event)
        self.refresh()

    def hideEvent(self, event):
        """Take the marks off the text."""
        super().hideEvent(event)
        self._unmark()

    def find(self, forward: bool = True, from_current: bool = False) -> None:
        """Select the next match (or the previous one), wrapping around; from_current may keep the selected one."""
        sheet = self._current_sheet()
        spans = self._mark(sheet)
        if not spans:
            self._show_result(spans, None)
            return
        current = sheet.current_span()
        if forward:
            boundary = _place(current.region, current.start if from_current else current.end)
            number = next((index for index, span in enumerate(spans) if _place(span.region, span.start) >= boundary), 0)
        else:
            boundary = _place(current.region, current.start)
            earlier = [index for index, span in enumerate(spans) if _place(span.region, span.end) <= boundary]
            number = earlier[-1] if earlier else len(spans) - 1
        sheet.select_span(spans[number])
        self._show_result(spans, number)
        self.reveal_requested.emit(sheet)

    def refresh(self) -> None:
        """Mark the matches of the current sheet again, after its text or the sheet changed; nothing moves."""
        if not self.isVisible():
            return
        sheet = self._current_sheet()
        spans = self._mark(sheet)
        current = sheet.current_span()
        self._show_result(spans, spans.index(current) if current in spans else None)

    def _search_from_here(self) -> None:
        """Search while the query is typed: the match under the cursor stays selected while it still fits."""
        if self.isVisible() and self._find_edit.text():
            self.find(from_current=True)
        else:
            self.refresh()

    def _on_smart_toggled(self) -> None:
        self._update_case_box()
        self._search_from_here()

    def _is_smart(self) -> bool:
        return not self._replacing and self._smart_button.isChecked()

    def _update_case_box(self) -> None:
        self._case_box.setEnabled(not self._is_smart())

    def _mark(self, sheet: PoemSheet) -> list[Span]:
        if sheet is not self._marked_sheet:
            self._unmark()
            self._marked_sheet = sheet
        spans = sheet.find_spans(self._matches)
        sheet.mark_found(spans)
        return spans

    def _unmark(self) -> None:
        if self._marked_sheet is not None and is_alive(self._marked_sheet.body_edit):
            self._marked_sheet.mark_found([])
        self._marked_sheet = None

    def _show_result(self, spans: list[Span], number: int | None) -> None:
        if not self._find_edit.text():
            text = ""
        elif not spans:
            text = "Не найдено"
        else:
            text = f"Найдено: {len(spans)}" if number is None else f"{number + 1} из {len(spans)}"
        self._result_label.setText(text)

    def _options(self) -> tuple[str, bool, bool]:
        return self._find_edit.text(), self._case_box.isChecked(), self._word_box.isChecked()

    def _matches(self, text: str) -> list[tuple[int, int]]:
        query, match_case, whole_word = self._options()
        if self._is_smart():
            return find_smart_matches(text, query, whole_word)
        return find_matches(text, query, match_case, whole_word)

    def _finder(self):
        query, match_case, whole_word = self._options()
        return replace_finder(query, self._replace_edit.text(), match_case, whole_word)

    def _replace_current(self) -> None:
        sheet = self._current_sheet()
        current = sheet.current_span()
        if sheet.path is not None and current in sheet.find_spans(self._matches):
            if current.region == TITLE_REGION:
                edits = self._finder()(sheet.title_edit.text())
                replacement = next(text for start, _, text in edits if start == current.start)
                sheet.replace_span(current, replacement)
                sheet.select_span(Span(TITLE_REGION, current.start, current.start + len(replacement)))
            else:
                replace_in_edit(sheet.body_edit, self._finder(), selection_only=True)
        self.find()

    def _replace_all(self) -> None:
        sheet = self._current_sheet()
        if sheet.path is None or not self._find_edit.text():
            return
        finder = self._finder()
        count = len(finder(sheet.title_edit.text()))
        if count:
            sheet.title_edit.setText(apply_to_text(sheet.title_edit.text(), finder))
        count += replace_in_edit(sheet.body_edit, finder)
        self._result_label.setText(f"Заменено: {count}")

    def _replace_everywhere(self) -> None:
        query, match_case, whole_word = self._options()
        if query:
            self.replace_everywhere_requested.emit(query, self._replace_edit.text(), match_case, whole_word)
