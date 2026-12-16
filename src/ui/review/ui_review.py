"""The workspace of the edits: the files a batch change touched and the files edited by hand in this session, each poem
before and after, side by side; the one after is editable.
"""

import os
from functools import partial
from html import escape
from pathlib import Path

from PyQt6.QtCore import QSignalBlocker, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QTextCursor
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QSplitter,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from components.auto_scroll import AutoScroller
from components.icon_button import IconButton
from components.auto_repeat import repeat_while_held
from components.hotkeys import CONTROL, add_hotkey, is_typing
from components.reading_shortcuts import LEAVE_KEYS, NEXT_KEYS, PREVIOUS_KEYS, add_reading_shortcuts
from components.scroll_link import ScrollLink
from components.toast import ToastKind
from components.zoom_shortcuts import add_zoom_shortcuts
from core.models import PoemDocument
from core.storage.batch_edit import BatchReview, FileChange
from core.storage.poem_files import read_poem
from core.storage.session_edits import session_edits
from core.text.text_diff import Change, changes_between, characters_in
from helpers.files import show_in_file_manager
from helpers.lifetime import run_after_delay
from themes.theme import theme_manager
from ui.library.sheet.poem_sheet import PoemSheet
from ui.library.sheet.sheet_marks import ChangeColors, ChangeMark
from ui.library.sheet.sheet_area import SheetArea

_LIST_WIDTH = 380
_MANUAL_COLUMN = 2
_REFRESH_DELAY_MS = 300
_LINE_BAND_ALPHA = 110
_WHITESPACE_SIGN = "\u2423"  # an open box: a space that was taken out or put in is seen
_GAP_SIGN = "^"
_KINDS = (("added", "добавлено"), ("changed", "изменено"), ("removed", "удалено"))
# As in the reading mode; with Ctrl the letters of turning and scrolling work in the text too, where a bare one types.
_NEXT_CHANGE_KEY = "Ctrl+N"
_PREVIOUS_CHANGE_KEY = "Ctrl+P"
_FILTERS = (
    ("Все файлы", lambda change: True),
    ("Изменено имя файла", lambda change: change.renamed),
    ("Изменено название", lambda change: change.title_changed),
    ("Изменён текст", lambda change: change.text_changed),
    (
        "Только оформление",
        lambda change: not (change.manual_only or change.renamed or change.title_changed or change.text_changed),
    ),
    ("Только ручные правки", lambda change: change.manual_only),
)


def _kinds(change: FileChange) -> str:
    if change.manual_only:
        return ""
    parts = (("имя", change.renamed), ("название", change.title_changed), ("текст", change.text_changed))
    kinds = [kind for kind, present in parts if present]
    return ", ".join(kinds) or "оформление"


def _manual_kinds(change: FileChange, poem: PoemDocument) -> str:
    """Say what was edited by hand: how the poem differs from the one the batch change wrote."""
    parts = (("название", poem.title != change.poem.title), ("текст", poem.body != change.poem.body))
    return ", ".join(kind for kind, present in parts if present)


def _difference_html(old: str, new: str, tokens: dict[str, str]) -> tuple[str, str]:
    """Return the old and the new text as HTML: the differing words on a colored background, the characters that
    differ in them on a stronger one; the colors are those of the kind of change (added, removed, changed).
    """
    old_parts, new_parts, old_position, new_position = [], [], 0, 0
    for change in changes_between(old, new):
        word_color = tokens[f"diff_{change.kind}"]
        old_parts.append(escape(old[old_position : change.old_start]))
        new_parts.append(escape(new[new_position : change.new_start]))
        old_cursor, new_cursor = change.old_start, change.new_start
        for part in characters_in(old, new, change):
            character_color = tokens[f"diff_{part.kind}_character"]
            old_parts += [
                _marked(old[old_cursor : part.old_start], word_color),
                _marked(old[part.old_start : part.old_end], character_color, strong=True),
            ]
            new_parts += [
                _marked(new[new_cursor : part.new_start], word_color),
                _marked(new[part.new_start : part.new_end], character_color, strong=True),
            ]
            old_cursor, new_cursor = part.old_end, part.new_end
        old_parts.append(_marked(old[old_cursor : change.old_end], word_color))
        new_parts.append(_marked(new[new_cursor : change.new_end], word_color))
        old_position, new_position = change.old_end, change.new_end
    return "".join(old_parts) + escape(old[old_position:]), "".join(new_parts) + escape(new[new_position:])


def _marked(text: str, color: str, *, strong: bool = False) -> str:
    """The text on a colored background; a strong mark makes spaces visible and shows an empty place with a sign."""
    if strong and not text.strip():
        text = _WHITESPACE_SIGN * len(text) if text else _GAP_SIGN
    return f'<span style="background-color: {color};">{escape(text)}</span>' if text else ""


class ReviewPage(QWidget):
    """Every file of the last batch change and every file edited by hand in this session: the list, and the poem before
    (copy of the original) and after.
    """

    open_requested = pyqtSignal(object)
    files_changed = pyqtSignal()
    status_message = pyqtSignal(str, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._review: BatchReview | None = None
        self._all: list[FileChange] = []  # the batch changes, then the files edited by hand that it did not touch
        self._shown: list[FileChange] = []
        self._current: FileChange | None = None
        self._manual: dict[Path, str] = {}  # by the backup copy, which a rename keeps
        self._touched = False
        self._is_fitted = False
        self._changes: list[Change] = []
        self._characters: list[Change] = []
        self._refresh_timer = QTimer(self)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.setInterval(_REFRESH_DELAY_MS)

        self._summary = QLabel("Здесь появятся пакетные и ручные правки этой сессии.")
        self._summary.setObjectName("mutedLabel")
        self._summary.setWordWrap(True)
        self._filter = QComboBox()
        self._files = QTreeWidget()
        self._files.setHeaderLabels(["Файл", "Пакетом", "Вручную"])
        self._files.setRootIsDecorated(False)
        self._files.setUniformRowHeights(True)
        header = self._files.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column in (1, _MANUAL_COLUMN):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        self._files.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        AutoScroller(self._files)
        folder_button = IconButton("fill/folder-open-fill.svg", "Папка с копиями оригиналов")
        self._errors_button = IconButton("line/error-warning-line.svg", "Ошибки обработки")
        self._errors_button.hide()
        self._revert_button = IconButton(
            "fill/history-fill.svg",
            "Вернуть исходный вариант (Ctrl+R): выделенное на любом листе или изменение под курсором. Удалённую строку "
            "возвращает щелчок по ней слева, целый блок строк — его выделение слева; любой текст справа можно править",
        )
        library_button = IconButton("fill/book-2-fill.svg", f"Открыть этот стих в библиотеке ({LEAVE_KEYS})")
        self._previous_file_button = IconButton(
            "fill/arrow-left-fill.svg", f"Предыдущий файл ({PREVIOUS_KEYS}, Ctrl+H)"
        )
        self._next_file_button = IconButton("fill/arrow-right-fill.svg", f"Следующий файл ({NEXT_KEYS}, Ctrl+L)")
        self._previous_file_button.setEnabled(False)
        self._next_file_button.setEnabled(False)
        self._previous_change_button = IconButton(
            "fill/arrow-up-s-fill.svg", f"Предыдущее изменение ({_PREVIOUS_CHANGE_KEY})"
        )
        self._next_change_button = IconButton(
            "fill/arrow-down-s-fill.svg", f"Следующее изменение ({_NEXT_CHANGE_KEY})"
        )
        for button in (self._revert_button, self._previous_change_button, self._next_change_button):
            button.setEnabled(False)
        self._position_label = QLabel()
        self._position_label.setObjectName("mutedLabel")
        self._legend = QLabel()
        self._legend.setTextFormat(Qt.TextFormat.RichText)
        self._header_label = QLabel()
        self._header_label.setTextFormat(Qt.TextFormat.RichText)
        self._header_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

        self._before_area, self._after_area = SheetArea("review_zoom"), SheetArea("review_zoom")
        self._before, self._after = PoemSheet(), PoemSheet()
        self._before_area.add_sheet(self._before)
        self._after_area.add_sheet(self._after)
        self._link_areas(self._before_area, self._after_area)

        desks = QSplitter()
        desks.addWidget(self._before_area)
        desks.addWidget(self._after_area)
        toolbar = QHBoxLayout()
        toolbar.addWidget(library_button)
        toolbar.addWidget(self._previous_file_button)
        toolbar.addWidget(self._next_file_button)
        toolbar.addSpacing(16)
        toolbar.addWidget(self._revert_button)
        toolbar.addSpacing(16)
        toolbar.addWidget(self._previous_change_button)
        toolbar.addWidget(self._next_change_button)
        toolbar.addWidget(self._position_label)
        toolbar.addStretch()
        toolbar.addWidget(self._legend)
        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.addWidget(self._header_label)
        right_layout.addLayout(toolbar)
        right_layout.addWidget(desks, 1)
        buttons = QHBoxLayout()
        buttons.addWidget(folder_button)
        buttons.addWidget(self._errors_button)
        buttons.addStretch()
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.addWidget(self._summary)
        left_layout.addWidget(self._filter)
        left_layout.addWidget(self._files, 1)
        left_layout.addLayout(buttons)
        body = QSplitter()
        body.addWidget(left)
        body.addWidget(right)
        body.setStretchFactor(1, 1)
        body.setSizes([_LIST_WIDTH, 2 * _LIST_WIDTH])
        main_layout = QVBoxLayout(self)
        main_layout.addWidget(body)

        self._filter.currentIndexChanged.connect(self._fill_files)
        self._files.currentItemChanged.connect(self._on_file_changed)
        self._refresh_timer.timeout.connect(self._refresh_marks)
        theme_manager.theme_changed.connect(self._show_legend)
        theme_manager.theme_changed.connect(self._show_marks)
        self._show_legend()
        self._after.body_edit.textChanged.connect(self._refresh_timer.start)
        self._after.title_edit.textChanged.connect(self._refresh_timer.start)
        self._after.body_edit.cursorPositionChanged.connect(self._show_marks)

        self._after.saved.connect(self._mark_touched)
        self._after.renamed.connect(self._on_renamed)
        self._after.status_message.connect(self.status_message)
        self._after.state_changed.connect(lambda: self._after_area.state_label.setText(self._after.state_text))
        self._after.language_changed.connect(self._after_area.show_language)
        self._after.errors_changed.connect(self._after_area.error_badge.set_count)
        folder_button.clicked.connect(self._show_backups)
        self._errors_button.clicked.connect(self._show_errors)
        self._revert_button.clicked.connect(self.revert_change)
        library_button.clicked.connect(self._open_in_library)
        self._previous_file_button.clicked.connect(partial(self._step, -1))
        self._next_file_button.clicked.connect(partial(self._step, 1))
        self._next_change_button.clicked.connect(partial(self._step_change, 1))
        self._previous_change_button.clicked.connect(partial(self._step_change, -1))
        repeat_while_held(
            self._previous_file_button,
            self._next_file_button,
            self._previous_change_button,
            self._next_change_button,
        )
        add_zoom_shortcuts(
            self,
            self._after_area.step_zoom,
            self._after_area.reset_zoom,
            self._after_area.fit_width,
            self._after_area.toggle_flow,
        )
        add_reading_shortcuts(self, self._leave, self._step, self._scroll)
        for key, action in (
            (Qt.Key.Key_H, partial(self._step, -1)),
            (Qt.Key.Key_L, partial(self._step, 1)),
            (Qt.Key.Key_J, partial(self._scroll, 1)),
            (Qt.Key.Key_K, partial(self._scroll, -1)),
            (Qt.Key.Key_N, partial(self._step_change, 1)),
            (Qt.Key.Key_P, partial(self._step_change, -1)),
        ):
            add_hotkey(self, CONTROL, key, action, repeat=True)
        add_hotkey(self, CONTROL, Qt.Key.Key_R, self.revert_change)

    def show_review(self, review: BatchReview) -> None:
        """Show the result of a batch change, starting with its first file."""
        self._review = review
        self._touched = False
        self._manual.clear()
        self._errors_button.setVisible(bool(review.errors))
        self._errors_button.setToolTip(f"Ошибки обработки: {len(review.errors)}")
        self._current = None  # the first file of the new run is shown
        self._rebuild()

    def refresh(self) -> None:
        """Add the files edited by hand since the last visit; the file on the sheets stays where it is."""
        if self.commit():
            self._rebuild()

    def has_changes(self) -> bool:
        """True when a batch change or a hand edit of this session still differs from the original."""
        return bool(self._collect())

    def commit(self) -> bool:
        """Save (or ask about) the edits of the poem on the right; False when the user cancelled."""
        return self._after.commit()

    def refresh_page_setup(self) -> None:
        """Show the page size and margins of the settings on both sheets."""
        self._before.apply_page_setup()
        self._after.apply_page_setup()

    def revert_change(self) -> None:
        """Put the old text back in place of the changes the selection touches on either sheet, else of the one under
        the cursor; a line that was taken out comes back whole, and the lines taken out at the cursor all together.
        """
        if self._refresh_timer.isActive():
            self._refresh_marks()  # the marks fit the text as it is now
        chosen = self._changes_to_revert()
        if not chosen:
            self.status_message.emit(
                "Курсор стоит не на изменении: поставьте его на отмеченное место или выделите нужное.",
                ToastKind.WARNING,
            )
            return
        old_text = self._before.body_edit.toPlainText()
        cursor = self._after.body_edit.textCursor()
        cursor.beginEditBlock()
        emptied = False
        for change in reversed(chosen):  # the end of the text first, so that the places before it stay where they are
            emptied = self._restore(cursor, change, old_text, emptied)
        cursor.endEditBlock()
        self._after.body_edit.setTextCursor(cursor)

    def _changes_to_revert(self) -> list[Change]:
        """The changes touched by the selection of the sheet in use; else the one under its cursor."""
        is_old = self._before.body_edit.hasFocus()
        cursor = (self._before if is_old else self._after).body_edit.textCursor()
        spans = [
            (change.old_start, change.old_end) if is_old else (change.new_start, change.new_end)
            for change in self._changes
        ]
        first, last = cursor.selectionStart(), cursor.selectionEnd()
        if cursor.hasSelection():
            return [
                change
                for change, (start, end) in zip(self._changes, spans)
                if (start < last and end > first) or (start == end and first <= start <= last)
            ]
        for change, (start, end) in zip(self._changes, spans):
            if start <= cursor.position() <= end:
                if start < end or not change.whole_line:
                    return [change]
                # nothing of it on this sheet: the lines taken out or put in here are one block
                return [
                    other
                    for other, (other_start, other_end) in zip(self._changes, spans)
                    if other.whole_line and other.kind == change.kind and other_start == start == other_end
                ]
        return []

    @staticmethod
    def _restore(cursor: QTextCursor, change: Change, old_text: str, emptied: bool) -> bool:
        """Undo one change in the poem on the right; a line is taken out or put in with one of its line breaks.

        emptied: the last line was taken out and an empty one is all that is left of the poem, so a line to put back
        takes its place. Returns whether that is so after this change.
        """
        document = cursor.document()
        old_part = old_text[change.old_start : change.old_end]
        start, end, emptied_now = change.new_start, change.new_end, False
        if change.kind == "removed" and change.whole_line:
            block = document.findBlock(change.new_start)
            if emptied:
                start = end = 0
            elif block.isValid():
                start = end = block.position()
                old_part += "\n"
            else:  # after the last line
                start = end = document.characterCount() - 1
                old_part = f"\n{old_part}"
        elif change.whole_line:
            block = document.findBlock(change.new_start)
            if block.next().isValid():
                start, end = block.position(), block.next().position()
            elif block.previous().isValid():
                start, end = block.position() - 1, block.position() + len(block.text())
            else:
                start, end, emptied_now = block.position(), block.position() + len(block.text()), True
            old_part = ""
        cursor.setPosition(start)
        cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
        cursor.insertText(old_part)
        return emptied_now

    def showEvent(self, event):
        """Give the keyboard to the left desk; fit the sheets to the width the first time."""
        super().showEvent(event)
        if not event.spontaneous():
            self._before_area.focus_desk()
        if not self._is_fitted:
            self._is_fitted = True
            run_after_delay(self, 0, self._fit_width)

    def hideEvent(self, event):
        """Tell the library when the files it shows were edited here."""
        super().hideEvent(event)
        if self._touched and not event.spontaneous():
            self._touched = False
            self.files_changed.emit()

    def _fit_width(self) -> None:
        """Zoom both desks so that a sheet fills its half, and start both at the top."""
        self._after_area.fit_width()
        self._show_tops()

    def _show_tops(self) -> None:
        self._before_area.show_sheet(self._before)
        self._after_area.show_sheet(self._after)

    @staticmethod
    def _link_areas(first: SheetArea, second: SheetArea) -> None:
        """Keep the zoom and the scrolling of two desks the same."""
        first.link_zoom(second)
        for first_bar, second_bar in zip(first.scroll_bars(), second.scroll_bars()):
            ScrollLink(first_bar, second_bar)

    def _rebuild(self) -> None:
        """Read the changes again: the list, its filters and the summary."""
        self._all = self._collect()
        selected = self._filter.currentData()
        with QSignalBlocker(self._filter):
            self._filter.clear()
            for caption, matches in _FILTERS:
                count = sum(1 for change in self._all if matches(change))
                if count:
                    self._filter.addItem(f"{caption} ({count})", matches)
            self._filter.setCurrentIndex(max(0, self._filter.findData(selected)))
        manual_count = sum(1 for change in self._all if change.manual_only)
        lines = []
        if self._review is not None:
            lines.append(
                f"Пакетом изменено файлов: {len(self._review.changes)} из {self._review.total} за "
                f"{self._review.elapsed}. Копии оригиналов хранятся в папке backups, пока не будет следующего "
                "изменения."
            )
        if manual_count:
            lines.append(f"Вручную за эту сессию: {manual_count}.")
        self._summary.setText("\n".join(lines) or "Здесь появятся пакетные и ручные правки этой сессии.")
        self._fill_files()

    def _collect(self) -> list[FileChange]:
        """The changes of the batch run, then the files edited by hand that it did not touch and that still differ;
        what was edited by hand is found again in either kind of file, so edits undone elsewhere disappear.
        """
        batch = list(self._review.changes) if self._review is not None else []
        batch_by_path = {os.path.normcase(change.new_path): change for change in batch}
        self._manual.clear()
        manual = []
        for edit in session_edits.changes():
            batch_change = batch_by_path.get(os.path.normcase(edit.new_path))
            original = batch_change or edit
            kinds = _manual_kinds(original, read_poem(edit.new_path))
            self._manual[original.backup] = kinds
            if kinds and batch_change is None:  # nothing left when the edits were undone
                manual.append(edit)
        return batch + manual

    def _fill_files(self) -> None:
        if not self.commit():
            return
        matches = self._filter.currentData() or _FILTERS[0][1]
        self._shown = [change for change in self._all if matches(change)]
        shown_path = self._current.new_path if self._current is not None else None
        with QSignalBlocker(self._files):
            self._files.clear()
            for change in self._shown:
                manual = self._manual.get(change.backup, "")
                item = QTreeWidgetItem([change.new_path.name, _kinds(change), manual])
                item.setToolTip(0, str(change.new_path))
                self._files.addTopLevelItem(item)
        if not self._shown:
            self._show_nothing()
            return
        row = next(
            (number for number, change in enumerate(self._shown) if change.new_path == shown_path), None
        )
        if row is None:
            self._files.setCurrentItem(self._files.topLevelItem(0))  # shows the first file
            return
        with QSignalBlocker(self._files):  # the file on the sheets stays: its scroll and cursor are kept
            self._files.setCurrentItem(self._files.topLevelItem(row))
        self._current = self._shown[row]
        self._update_step_buttons()
        self._drop_marks()
        self._after.follow_disk()  # the library may have saved it since
        self._refresh_marks()

    def _show_nothing(self) -> None:
        """Empty the sheets when no change is left, for instance after the last edit was undone in the library."""
        self._current = None
        self._changes = []
        self._before.clear()
        self._after.clear()
        self._before.header.hide()
        self._after.header.hide()
        self._header_label.clear()
        self._position_label.clear()
        for button in (
            self._previous_file_button,
            self._next_file_button,
            self._revert_button,
            self._previous_change_button,
            self._next_change_button,
        ):
            button.setEnabled(False)
        for area, sheet in ((self._before_area, self._before), (self._after_area, self._after)):
            area.set_dimmed(sheet, True)

    def _show_backups(self) -> None:
        folder = self._review.backup_folder if self._review is not None else session_edits.folder
        if folder is not None:
            show_in_file_manager(folder)

    def _update_step_buttons(self) -> None:
        row = self._shown.index(self._current)
        self._previous_file_button.setEnabled(row > 0)
        self._next_file_button.setEnabled(row < len(self._shown) - 1)

    def _on_file_changed(self, item: QTreeWidgetItem | None, previous: QTreeWidgetItem | None) -> None:
        if item is None:
            return
        self._mark_manual_edits()  # the delayed refresh may not have run for the poem being left
        if not self.commit():
            with QSignalBlocker(self._files):
                self._files.setCurrentItem(previous)
            return
        self._show_change(self._shown[self._files.indexOfTopLevelItem(item)])

    def _step(self, direction: int) -> None:
        row = self._files.indexOfTopLevelItem(self._files.currentItem()) + direction
        if 0 <= row < self._files.topLevelItemCount():
            self._files.setCurrentItem(self._files.topLevelItem(row))

    def _scroll(self, direction: int) -> None:
        # the linked desk follows; the longer one leads, so that its end can be reached
        areas = (self._before_area, self._after_area)
        max(areas, key=lambda area: area.scroll_bars()[1].maximum()).scroll_lines(direction)

    def _leave(self) -> None:
        """Esc in the text goes back to the keys of reading; else the poem opens in the library."""
        if is_typing():
            self._before_area.focus_desk()
        else:
            self._open_in_library()

    def _show_change(self, change: FileChange) -> None:
        self._drop_marks()
        self._current = change
        self._update_step_buttons()
        for sheet in (self._before, self._after):
            sheet.root = change.root or self._review.root
        try:
            self._before.show_poem(read_poem(change.backup), True)
        except Exception as error:
            self._before.clear()
            message = f"Не удалось прочитать копию оригинала: {error}"
            self.status_message.emit(message, ToastKind.ERROR)
        self._after.load(change.new_path)
        self._before.header.show()
        self._after.header.show()
        self._before.header.describe(change.old_path, "", "до обработки", False)
        self._after.header.describe(change.new_path, "", "после обработки", False)
        self._refresh_marks()
        self._show_tops()

    def _drop_marks(self) -> None:
        """Forget the marks before a poem is loaded again: spans of the old text lie outside the new one."""
        self._changes, self._characters = [], []
        for sheet in (self._before, self._after):
            sheet.clear_changed_spans()

    def _refresh_marks(self) -> None:
        """Find what differs between the two poems, as they are now, and say what differs in the names."""
        old_text, new_text = self._before.body_edit.toPlainText(), self._after.body_edit.toPlainText()
        self._changes = changes_between(old_text, new_text)
        self._characters = [part for change in self._changes for part in characters_in(old_text, new_text, change)]
        self._header_label.setText(self._header_html())
        unchanged = not self._changes
        self._before_area.set_dimmed(self._before, unchanged)
        self._after_area.set_dimmed(self._after, unchanged)
        for button in (self._revert_button, self._previous_change_button, self._next_change_button):
            button.setEnabled(not unchanged)
        self._mark_manual_edits()
        self._show_marks()

    def _current_item(self) -> QTreeWidgetItem | None:
        """The row of the poem on the sheets; the selected row is already another one while this one is being left."""
        if self._current not in self._shown:
            return None
        return self._files.topLevelItem(self._shown.index(self._current))

    def _mark_manual_edits(self) -> None:
        """Show in the list what was edited by hand in the poem on the right; nothing once the edits are undone."""
        item = self._current_item()
        if item is None or self._after.path != self._current.new_path:
            return
        manual = _manual_kinds(self._current, self._after.current_poem())
        self._manual[self._current.backup] = manual
        item.setText(_MANUAL_COLUMN, manual)

    def _show_marks(self) -> None:
        """Mark the changes on both sheets; the one the cursor of the poem on the right is on stands out."""
        position = self._after.body_edit.textCursor().position()
        current = next(
            (number for number, change in enumerate(self._changes) if change.new_start <= position <= change.new_end),
            None,
        )
        colors = {kind: self._colors(kind) for kind, _ in _KINDS}
        self._before.show_changed_spans(
            [ChangeMark(change.old_start, change.old_end, colors[change.kind]) for change in self._changes],
            [ChangeMark(part.old_start, part.old_end, colors[part.kind]) for part in self._characters],
            current,
        )
        self._after.show_changed_spans(
            [ChangeMark(change.new_start, change.new_end, colors[change.kind]) for change in self._changes],
            [ChangeMark(part.new_start, part.new_end, colors[part.kind]) for part in self._characters],
            current,
        )
        count = len(self._changes)
        self._position_label.setText(
            "Текст стиха не изменён"
            if not count
            else f"Изменение {current + 1} из {count}"
            if current is not None
            else f"Изменений: {count}"
        )

    def _step_change(self, direction: int) -> None:
        """Move the cursor of the poem on the right to the next or the previous change, wrapping around."""
        if not self._changes:
            return
        position = self._after.body_edit.textCursor().position()
        if direction > 0:
            target = next((change for change in self._changes if change.new_start > position), self._changes[0])
        else:
            target = next(
                (change for change in reversed(self._changes) if change.new_start < position), self._changes[-1]
            )
        cursor = self._after.body_edit.textCursor()
        cursor.setPosition(target.new_start)
        self._after.body_edit.setTextCursor(cursor)
        self._after_area.reveal_cursor(self._after)

    def _show_legend(self) -> None:
        """Say what the colors mean."""
        tokens = theme_manager.tokens
        items = []
        for kind, caption in _KINDS:
            color = tokens[f"diff_{kind}_character"]
            items.append(f'<span style="color: {color};">&#9679;</span> {caption}')
        self._legend.setText("&nbsp;&nbsp;&nbsp;".join(items))

    @staticmethod
    def _colors(kind: str) -> ChangeColors:
        """The colors of the marks of one kind of change: added, removed or changed."""
        tokens = theme_manager.tokens
        line = QColor(tokens[f"diff_{kind}"])
        line.setAlpha(_LINE_BAND_ALPHA)
        return ChangeColors(
            QColor(tokens[f"diff_{kind}"]),
            QColor(tokens[f"diff_{kind}_current"]),
            QColor(tokens[f"diff_{kind}_character"]),
            line,
        )

    def _header_html(self) -> str:
        if self._current is None:
            return ""
        rows = []
        for caption, old, new in (
            ("Имя файла", self._current.old_path.name, self._current.new_path.name),
            ("Название", self._before.title_edit.text(), self._after.title_edit.text()),
        ):
            if old != new:
                old_html, new_html = _difference_html(old, new, theme_manager.tokens)
                rows.append(f"{caption}: было {old_html}, стало {new_html}")
        return "<br>".join(rows) or "Имя файла и название не менялись."

    def _mark_touched(self, *_) -> None:
        self._touched = True

    def _on_renamed(self, old: Path, new: Path) -> None:
        """Follow the file when editing the title gave it another name."""
        self._touched = True
        renamed = self._current._replace(new_path=new)
        lists = (self._all, self._shown, *([self._review.changes] if self._review is not None else []))
        for changes in lists:
            changes[:] = [renamed if change is self._current else change for change in changes]
        self._current = renamed
        item = self._current_item()
        item.setText(0, new.name)
        item.setToolTip(0, str(new))
        self._refresh_marks()

    def _open_in_library(self) -> None:
        if self._current is not None and self.commit():
            self.open_requested.emit(self._current.new_path)

    def _show_errors(self) -> None:
        QMessageBox.warning(self, "Ошибки обработки", "\n".join(self._review.errors))
