"""After a batch change: every changed file with its name and text before and after, to check the result by eye."""
from functools import partial
from html import escape
from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QKeySequence, QShortcut, QTextCursor
from PyQt6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QMessageBox, QPlainTextEdit, QPushButton, QSplitter,
    QTextEdit, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from core.models import PoemDocument
from core.storage.batch_edit import FileChange
from core.storage.poem_files import read_poem
from core.text.text_diff import Change, changes_between
from helpers.files import show_in_file_manager
from themes.theme import theme_manager

_WINDOW_SIZE = (1180, 720)
_LIST_WIDTH = 340
# as in vim and in Emacs: j and k, or Ctrl+N and Ctrl+P; nothing else in this dialog uses them
_NEXT_KEYS = ("J", "Ctrl+N")
_PREVIOUS_KEYS = ("K", "Ctrl+P")
_FILTERS = (
    ("Все файлы", lambda change: True),
    ("Изменено имя файла", lambda change: change.renamed),
    ("Изменён текст", lambda change: change.text_changed),
    ("Только оформление", lambda change: not change.renamed and not change.text_changed),
)


def _poem_text(poem: PoemDocument) -> str:
    return f"{poem.title}\n\n{poem.body}" if poem.title else poem.body


def _kinds(change: FileChange) -> str:
    kinds = [kind for kind, present in (("имя", change.renamed), ("текст", change.text_changed)) if present]
    return ", ".join(kinds) or "оформление"


def _marked(text: str, spans: list[tuple[int, int]], color: str) -> str:
    """Return the text as HTML with the spans on a colored background."""
    parts, position = [], 0
    for start, end in spans:
        parts.append(escape(text[position:start]))
        parts.append(f'<span style="background-color: {color};">{escape(text[start:end])}</span>')
        position = end
    return "".join(parts) + escape(text[position:])


class BatchReviewDialog(QDialog):
    """The files a batch change touched; the text before and after is side by side, with the changes marked."""

    def __init__(
        self, title: str, changes: list[FileChange], total: int, elapsed: str, errors: list[str], backup_folder: Path,
        parent: QWidget,
    ):
        super().__init__(parent)
        self.setWindowTitle(f"{title}: проверка изменений")
        self.chosen_path: Path | None = None
        self._changes = changes
        self._shown: list[FileChange] = []
        self._differences: list[Change] = []
        self._current = -1
        self._backup_folder = backup_folder
        self._error_text = "\n".join(errors)
        colors = theme_manager.tokens
        self._removed_color, self._added_color = colors["diff_removed"], colors["diff_added"]

        summary = QLabel(f"Изменено файлов: {len(changes)} из {total} за {elapsed}. Копии оригиналов хранятся в папке backups.")
        summary.setWordWrap(True)
        self._filter = QComboBox()
        for caption, matches in _FILTERS:
            count = sum(1 for change in changes if matches(change))
            if count:
                self._filter.addItem(f"{caption} ({count})", matches)
        self._files = QTreeWidget()
        self._files.setHeaderLabels(["Файл", "Что изменено"])
        self._files.setRootIsDecorated(False)
        self._files.setUniformRowHeights(True)
        self._files.setColumnWidth(0, 220)
        self._name_label = QLabel()
        self._name_label.setTextFormat(Qt.TextFormat.RichText)
        self._name_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._old_pane, self._new_pane = self._make_pane(), self._make_pane()
        self._position_label = QLabel()
        self._previous_button = QPushButton("← Предыдущее (K)")
        self._next_button = QPushButton("Следующее (J) →")
        self._previous_button.setAutoDefault(False)
        self._next_button.setAutoDefault(False)

        texts = QSplitter()
        for caption, pane in (("До (копия оригинала)", self._old_pane), ("После", self._new_pane)):
            column = QWidget()
            column_layout = QVBoxLayout(column)
            column_layout.setContentsMargins(0, 0, 0, 0)
            column_layout.addWidget(QLabel(caption))
            column_layout.addWidget(pane)
            texts.addWidget(column)
        navigation = QHBoxLayout()
        navigation.addWidget(self._previous_button)
        navigation.addWidget(self._next_button)
        navigation.addWidget(self._position_label, 1)
        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.addWidget(self._name_label)
        right_layout.addWidget(texts, 1)
        right_layout.addLayout(navigation)
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.addWidget(self._filter)
        left_layout.addWidget(self._files, 1)
        body = QSplitter()
        body.addWidget(left)
        body.addWidget(right)
        body.setStretchFactor(1, 1)
        body.setSizes([_LIST_WIDTH, _WINDOW_SIZE[0] - _LIST_WIDTH])

        buttons = QDialogButtonBox()
        buttons.addButton("Закрыть", QDialogButtonBox.ButtonRole.RejectRole)
        open_button = buttons.addButton("Открыть в редакторе", QDialogButtonBox.ButtonRole.ActionRole)
        backups_button = buttons.addButton("Папка с копиями", QDialogButtonBox.ButtonRole.ActionRole)
        if errors:
            buttons.addButton(f"Ошибки: {len(errors)}", QDialogButtonBox.ButtonRole.ActionRole).clicked.connect(self._show_errors)
        buttons.rejected.connect(self.reject)
        open_button.clicked.connect(self._open_current)
        backups_button.clicked.connect(lambda: show_in_file_manager(self._backup_folder))
        main_layout = QVBoxLayout(self)
        for widget in (summary, body, buttons):
            main_layout.addWidget(widget, 1 if widget is body else 0)

        self._filter.currentIndexChanged.connect(self._fill_files)
        self._files.currentItemChanged.connect(self._on_file_changed)
        self._previous_button.clicked.connect(partial(self._step, -1))
        self._next_button.clicked.connect(partial(self._step, 1))
        for keys, direction in ((_NEXT_KEYS, 1), (_PREVIOUS_KEYS, -1)):
            for key in keys:
                QShortcut(QKeySequence(key), self, activated=partial(self._step, direction))
        self._link_scrolling(self._old_pane, self._new_pane)
        self._fill_files()
        self.resize(*_WINDOW_SIZE)

    @staticmethod
    def _make_pane() -> QPlainTextEdit:
        pane = QPlainTextEdit()
        pane.setReadOnly(True)
        return pane

    @staticmethod
    def _link_scrolling(first: QPlainTextEdit, second: QPlainTextEdit) -> None:
        """Keep two panes with the same lines at the same place."""
        first_bar, second_bar = first.verticalScrollBar(), second.verticalScrollBar()
        first_bar.valueChanged.connect(lambda value: second_bar.setValue(value) if second_bar.value() != value else None)
        second_bar.valueChanged.connect(lambda value: first_bar.setValue(value) if first_bar.value() != value else None)

    def _fill_files(self) -> None:
        matches = self._filter.currentData() or _FILTERS[0][1]
        self._shown = [change for change in self._changes if matches(change)]
        self._files.clear()
        for change in self._shown:
            item = QTreeWidgetItem([change.new_path.name, _kinds(change)])
            item.setToolTip(0, str(change.new_path))
            self._files.addTopLevelItem(item)
        if self._shown:
            self._files.setCurrentItem(self._files.topLevelItem(0))

    def _on_file_changed(self, item: QTreeWidgetItem | None) -> None:
        if item is None:
            return
        change = self._shown[self._files.indexOfTopLevelItem(item)]
        try:
            old_text = _poem_text(read_poem(change.backup))
        except Exception as error:
            old_text = f"Не удалось прочитать копию оригинала: {error}"
        new_text = _poem_text(change.poem)
        self._differences = changes_between(old_text, new_text)
        self._old_pane.setPlainText(old_text)
        self._new_pane.setPlainText(new_text)
        self._mark(self._old_pane, [(found.old_start, found.old_end) for found in self._differences], self._removed_color)
        self._mark(self._new_pane, [(found.new_start, found.new_end) for found in self._differences], self._added_color)
        self._name_label.setText(self._name_html(change))
        self._current = -1
        self._go_to(0)

    def _name_html(self, change: FileChange) -> str:
        if not change.renamed:
            return f"Имя файла не менялось: {escape(change.new_path.name)}"
        old_name, new_name = change.old_path.name, change.new_path.name
        differences = changes_between(old_name, new_name)
        old_html = _marked(old_name, [(found.old_start, found.old_end) for found in differences], self._removed_color)
        new_html = _marked(new_name, [(found.new_start, found.new_end) for found in differences], self._added_color)
        return f"Было: {old_html}<br>Стало: {new_html}"

    @staticmethod
    def _mark(pane: QPlainTextEdit, spans: list[tuple[int, int]], color: str) -> None:
        selections = []
        for start, end in spans:
            if end > start:
                selection = QTextEdit.ExtraSelection()
                selection.cursor = QTextCursor(pane.document())
                selection.cursor.setPosition(start)
                selection.cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
                selection.format.setBackground(QColor(color))
                selections.append(selection)
        pane.setExtraSelections(selections)

    def _step(self, direction: int) -> None:
        self._go_to(self._current + direction)

    def _go_to(self, number: int) -> None:
        """Show the change with this number in both panes, or say that the text did not change."""
        count = len(self._differences)
        self._previous_button.setEnabled(count > 1)
        self._next_button.setEnabled(count > 1)
        if not count:
            self._position_label.setText("Текст не менялся: изменены только имя файла или оформление (шрифт).")
            return
        self._current = number % count
        difference = self._differences[self._current]
        for pane, start, end in (
            (self._old_pane, difference.old_start, difference.old_end), (self._new_pane, difference.new_start, difference.new_end),
        ):
            cursor = QTextCursor(pane.document())
            cursor.setPosition(start)
            cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
            pane.setTextCursor(cursor)
            pane.centerCursor()
        self._position_label.setText(f"Изменение {self._current + 1} из {count}")

    def _open_current(self) -> None:
        item = self._files.currentItem()
        if item is not None:
            self.chosen_path = self._shown[self._files.indexOfTopLevelItem(item)].new_path
            self.accept()

    def _show_errors(self) -> None:
        QMessageBox.warning(self, "Ошибки", self._error_text)
