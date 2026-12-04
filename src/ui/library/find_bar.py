"""Find and replace in the open poem, and replace in every poem of the library."""
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QTextCursor
from PyQt6.QtWidgets import QCheckBox, QFrame, QGridLayout, QLabel, QLineEdit, QPushButton

from components.auto_repeat import repeat_while_held
from components.icon_button import IconButton
from components.toggle_panel import TogglePanel
from core.text.find_replace import find_matches, replace_finder
from core.text.rich_edit import apply_to_text
from ui.library.poem_sheet import PoemSheet
from ui.library.rich_text import replace_in_edit


class FindBar(TogglePanel, QFrame):
    """Two fields and the usual buttons; works on the sheet returned by current_sheet."""

    replace_everywhere_requested = pyqtSignal(str, str, bool, bool)
    reveal_requested = pyqtSignal(object)

    def __init__(self, current_sheet, parent=None):
        super().__init__(parent)
        self._current_sheet = current_sheet
        self._find_edit = QLineEdit()
        self._find_edit.setPlaceholderText("Найти")
        self._replace_edit = QLineEdit()
        self._replace_edit.setPlaceholderText("Заменить на")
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

        main_layout = QGridLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.addWidget(self._find_edit, 0, 0)
        main_layout.addWidget(previous_button, 0, 1)
        main_layout.addWidget(next_button, 0, 2)
        main_layout.addWidget(self._case_box, 0, 3)
        main_layout.addWidget(self._word_box, 0, 4)
        main_layout.addWidget(self._result_label, 0, 5)
        main_layout.addWidget(close_button, 0, 6)
        main_layout.addWidget(self._replace_edit, 1, 0)
        main_layout.addWidget(replace_button, 1, 1, 1, 3)
        main_layout.addWidget(replace_all_button, 1, 4)
        main_layout.addWidget(everywhere_button, 1, 5, 1, 2)
        main_layout.setColumnStretch(0, 1)
        self.hide()

        self._find_edit.textChanged.connect(lambda: self._result_label.clear())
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

    def open_panel(self, selected: str) -> None:
        """Show the bar, searching for the selected text."""
        if selected and "\n" not in selected:
            self._find_edit.setText(selected)
        self.show()
        self._find_edit.setFocus()
        self._find_edit.selectAll()

    def keyPressEvent(self, event):
        """Enter finds the next or previous match, Esc closes."""
        if event.key() == Qt.Key.Key_Escape:
            self.hide()
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.find(forward=not event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        else:
            super().keyPressEvent(event)

    def find(self, forward: bool = True) -> None:
        """Select the next match after the cursor (or the previous one), wrapping around."""
        sheet = self._current_sheet()
        spans = self._spans(sheet)
        if not spans:
            self._result_label.setText("Не найдено")
            return
        cursor = sheet.body_edit.textCursor()
        if forward:
            number = next((index for index, span in enumerate(spans) if span[0] >= cursor.selectionEnd()), 0)
        else:
            earlier = [index for index, span in enumerate(spans) if span[1] <= cursor.selectionStart()]
            number = earlier[-1] if earlier else len(spans) - 1
        cursor.setPosition(spans[number][0])
        cursor.setPosition(spans[number][1], QTextCursor.MoveMode.KeepAnchor)
        sheet.body_edit.setTextCursor(cursor)
        self._result_label.setText(f"{number + 1} из {len(spans)}")
        self.reveal_requested.emit(sheet)

    def _spans(self, sheet: PoemSheet) -> list[tuple[int, int]]:
        spans = []
        block = sheet.body_edit.document().begin()
        while block.isValid():
            spans.extend(
                (block.position() + start, block.position() + end)
                for start, end in find_matches(block.text(), *self._options())
            )
            block = block.next()
        return spans

    def _options(self) -> tuple[str, bool, bool]:
        return self._find_edit.text(), self._case_box.isChecked(), self._word_box.isChecked()

    def _finder(self):
        query, match_case, whole_word = self._options()
        return replace_finder(query, self._replace_edit.text(), match_case, whole_word)

    def _replace_current(self) -> None:
        sheet = self._current_sheet()
        cursor = sheet.body_edit.textCursor()
        if sheet.path is not None and (cursor.selectionStart(), cursor.selectionEnd()) in self._spans(sheet):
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
