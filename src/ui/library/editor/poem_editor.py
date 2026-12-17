"""The poem editor: toolbars, the open sheet and, beside it, the duplicates being compared."""

from functools import partial
from pathlib import Path

from PyQt6.QtCore import QTimer, Qt, pyqtSignal
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import QFileDialog, QHBoxLayout, QSplitter, QVBoxLayout, QWidget

from components.badge_button import BadgeButton
from components.icon_button import IconButton
from components.hotkeys import CONTROL, NO_MODIFIER, add_hotkey
from components.toast import ToastKind, copy_text_with_toast, open_with_toast, show_toast
from components.tree_toggle_button import TreeToggleButton
from components.zoom_shortcuts import add_zoom_shortcuts
from core.storage.collection_files import is_collection
from core.text.poem_text import TextStatistics, text_statistics
from core.text.spelling import spell_checker
from helpers.lifetime import is_alive
from settings.config import config
from ui.dialogs.print_dialog import print_files
from ui.library.editor.compare_panel import ComparePanel
from ui.library.editor.find_bar import FindBar
from ui.library.editor.format_bar import FormatBar
from ui.library.sheet.poem_sheet import PoemSheet
from ui.library.sheet.sheet_area import SheetArea
from ui.library.editor.spelling_panel import SpellingPanel

_OPEN_FILTER = "Стихи (*.docx *.txt);;Word (*.docx);;Текст (*.txt)"
_STATISTICS_DELAY_MS = 120


def _statistics_details(statistics: TextStatistics) -> str:
    """Format the full structure of a text for the status tooltip."""
    return "\n".join(
        (
            f"Строк: {statistics.lines} (непустых: {statistics.nonempty_lines})",
            f"Слов: {statistics.words}",
            f"Символов: {statistics.characters}",
            f"Символов без пробелов: {statistics.characters_without_whitespace}",
            f"Строф: {statistics.stanzas}",
        )
    )


class PoemEditor(QWidget):
    """The primary sheet on the left and the optional compare panel on the right."""

    saved = pyqtSignal(object, object)
    renamed = pyqtSignal(object, object)
    current_changed = pyqtSignal()
    compare_requested = pyqtSignal()
    collection_requested = pyqtSignal(object)
    status_message = pyqtSignal(str, object)
    errors_changed = pyqtSignal(object, int)
    file_requested = pyqtSignal()
    file_emptied = pyqtSignal()
    batch_requested = pyqtSignal(object)
    tree_toggle_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.root = Path()
        self.sheet = PoemSheet()
        self._active = self.sheet
        self._zoom_before_compare = 0

        self._tree_button = TreeToggleButton()
        new_button = IconButton("fill/file-add-fill.svg", "Закрыть файл и открыть пустой лист (Ctrl+N)")
        open_button = IconButton("fill/file-open-fill.svg", "Открыть файл DOCX или TXT (Ctrl+O)")
        find_button = IconButton("fill/search-fill.svg", "Найти в стихе (Ctrl+F)")
        replace_button = IconButton("fill/find-replace-fill.svg", "Найти и заменить (Ctrl+H)")
        copy_button = IconButton("line/clipboard-line.svg", "Скопировать весь стих с названием")
        print_button = IconButton("line/printer-line.svg", "Печать стиха (Ctrl+P)")
        external_button = IconButton("fill/external-link-fill.svg", "Открыть файл в программе по умолчанию")
        self._sync_button = IconButton("fill/link-m-fill.svg", "", checkable=True)
        self._copies_button = BadgeButton(
            "fill/file-copy-fill.svg", "Дубликатов: {count}. Сравнить", "duplicateBadge", "duplicate"
        )
        self.format_bar = FormatBar(self.refresh_spelling)
        self.find_bar = FindBar(self.active_sheet)
        self.area = SheetArea("editor_zoom")
        self._statistics_timer = QTimer(self)
        self._statistics_timer.setSingleShot(True)
        self._statistics_timer.setInterval(_STATISTICS_DELAY_MS)
        self._statistics_timer.timeout.connect(self._show_statistics)
        self._statistics_sheet: PoemSheet | None = None
        self.compare = ComparePanel(self._connect_sheet)
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.addWidget(self.area)
        self.splitter.addWidget(self.compare)
        self.area.add_status_widget(self._copies_button)
        self.area.link_zoom(self.compare.area)  # the scrolling cannot be linked: there may be several duplicates
        self.spelling = SpellingPanel()

        file_layout = QHBoxLayout()
        for button in (
            self._tree_button,
            new_button,
            open_button,
            find_button,
            replace_button,
            copy_button,
            print_button,
            external_button,
            self._sync_button,
        ):
            file_layout.addWidget(button)
        file_layout.addStretch()
        main_layout = QVBoxLayout(self)
        main_layout.addLayout(file_layout)
        main_layout.addWidget(self.format_bar)
        main_layout.addWidget(self.find_bar)
        desk_layout = QHBoxLayout()
        desk_layout.addWidget(self.splitter, 1)
        desk_layout.addWidget(self.spelling)
        main_layout.addLayout(desk_layout, 1)

        self._connect_sheet(self.sheet)
        self.area.add_sheet(self.sheet)
        self.format_bar.set_sheet(self.sheet)
        self.sheet.file_requested.connect(self.file_requested)
        self.sheet.emptied.connect(self.file_emptied)
        self.sheet.show_blank()
        self._sync_button.setChecked(config.get("sync_file_name"))
        self._update_sync_tooltip()

        self._tree_button.clicked.connect(self.tree_toggle_requested)
        new_button.clicked.connect(self.close_document)
        open_button.clicked.connect(self._choose_file)
        find_button.clicked.connect(self.toggle_find)
        replace_button.clicked.connect(self.toggle_replace)
        copy_button.clicked.connect(self._copy_poem)
        print_button.clicked.connect(self._print_poem)
        external_button.clicked.connect(self._open_externally)
        self._sync_button.toggled.connect(self._on_sync_toggled)
        self._copies_button.clicked.connect(self.compare_requested)
        self.format_bar.batch_requested.connect(self.batch_requested)
        self.find_bar.reveal_requested.connect(self._reveal)
        self.compare.close_requested.connect(self.close_compare)
        self.compare.spelling_requested.connect(self.toggle_spelling)
        self.area.error_badge.clicked.connect(lambda: self.toggle_spelling(self.sheet))
        self.spelling.reveal_requested.connect(self._reveal)
        self.spelling.dictionary_changed.connect(self.refresh_spelling)
        add_zoom_shortcuts(self, self._step_zoom, self._reset_zoom, self.area.fit_width, self.area.toggle_flow)
        for key, action in (
            (Qt.Key.Key_S, self._save_active),
            (Qt.Key.Key_O, self._choose_file),
            (Qt.Key.Key_N, self.close_document),
            (Qt.Key.Key_F, self.toggle_find),
            (Qt.Key.Key_H, self.toggle_replace),
            (Qt.Key.Key_P, self._print_poem),
        ):
            add_hotkey(self, CONTROL, key, action, window_wide=True)
        add_hotkey(self, NO_MODIFIER, Qt.Key.Key_F7, self.toggle_spelling, window_wide=True)
        # Esc stays a Qt shortcut: an input or a list that needs the key can claim it before the shortcut fires
        QShortcut(QKeySequence(Qt.Key.Key_Escape), self, self._escape)

    @property
    def current_path(self) -> Path | None:
        """The file on the left sheet, None when nothing is open."""
        return self.sheet.path

    def sheets(self) -> list[PoemSheet]:
        """The primary sheet and the compared ones."""
        return [self.sheet, *self.compare.area.sheets]

    def refresh_page_setup(self) -> None:
        """Show the page size and margins of the settings on every sheet."""
        for sheet in self.sheets():
            sheet.apply_page_setup()

    def show_tree_state(self, tree_shown: bool) -> None:
        """Follow the file tree: the button shows what its next click does."""
        self._tree_button.show_state(tree_shown)

    def active_sheet(self) -> PoemSheet:
        """The sheet the cursor was in last (the left one when that duplicate was removed)."""
        return self._active if is_alive(self._active.body_edit) else self.sheet

    def set_root(self, root: Path) -> None:
        """Set the library folder; files outside it are never renamed."""
        self.root = self.sheet.root = root

    def open_document(self, path: Path) -> bool:
        """Open a poem on the left; False when it is a collection or the user kept an unsaved one."""
        if path == self.sheet.path:
            return True
        if is_collection(path):
            self.collection_requested.emit(path)
            return False
        if not self.commit():
            return False
        self.close_compare()
        if self.spelling.isVisible():
            self.spelling.close_panel()  # it belongs to the previous poem; a click on a badge opens it again
        self.sheet.load(path)
        self.area.show_sheet(self.sheet)
        self._activate(self.sheet)
        self.current_changed.emit()
        return True

    def show_compare(self, paths: list[Path]) -> None:
        """Open the duplicates beside the left sheet."""
        if not self.commit():
            return
        was_hidden = self.compare.isHidden()
        self.compare.show_files(paths, self.root)
        self._activate(self.sheet)
        if was_hidden:
            self._zoom_before_compare = self.area.zoom
            half = self.splitter.width() // 2
            self.splitter.setSizes([half, half])
            self.area.fit_width()

    def close_compare(self) -> None:
        """Save the compared sheets and hide the panel."""
        if self.compare.isHidden() or not all(sheet.commit() for sheet in self.compare.area.sheets):
            return
        self._activate(self.sheet)
        self.compare.clear()
        self.compare.hide()
        self.area.set_zoom(self._zoom_before_compare)

    def commit(self) -> bool:
        """Save (or ask about) every unsaved sheet; returns False when the user cancelled."""
        return all(sheet.commit() for sheet in self.sheets())

    def reload(self) -> None:
        """Read every open file again after it was changed on disk."""
        for sheet in self.sheets():
            if sheet.path is not None:
                sheet.load(sheet.path)
        self.format_bar.refresh()

    def relocate(self, moves: list[tuple[Path, Path]]) -> None:
        """Follow open files that were moved or renamed."""
        for sheet in self.sheets():
            sheet.relocate(moves)

    def show_title(self, path: Path, title: str) -> None:
        """Show the new title of an open file whose name changed."""
        for sheet in self.sheets():
            if sheet.path == path:
                sheet.show_new_title(title)

    def close_path(self, path: Path) -> None:
        """Close the sheets of a deleted file or folder."""
        self._activate(self.sheet)
        self.compare.remove_file(path)
        if self.sheet.is_inside(path):
            self._show_blank()

    def close_document(self) -> None:
        """Close the open poem (saving its changes) and show the blank sheet, where typing makes a new file."""
        if self.commit():
            self._show_blank()
            self.sheet.title_edit.setFocus()

    def _show_blank(self) -> None:
        self.sheet.show_blank()
        self.close_compare()
        self.current_changed.emit()

    def attach_new_file(self, path: Path) -> None:
        """Make the file just created the one of the blank sheet, which keeps the text typed so far."""
        self.sheet.attach_file(path)
        self._activate(self.sheet)
        self.current_changed.emit()

    def set_copy_count(self, count: int) -> None:
        """Show how many duplicates the left poem has."""
        self._copies_button.set_count(count)

    def toggle_spelling(self, sheet: PoemSheet | None = None) -> None:
        """Open the spelling pane for a sheet (the active one by default), or close it when it is open for that sheet.
        """
        self.spelling.toggle_panel(sheet or self.active_sheet())

    def open_spelling(self) -> None:
        """Open the spelling pane for the active sheet, from its first word."""
        self.spelling.open_panel(self.active_sheet())

    def toggle_find(self) -> None:
        """Show or hide the search in the open poem."""
        self.find_bar.toggle_panel(self.selected_text(), False)

    def toggle_replace(self) -> None:
        """Show or hide find and replace."""
        self.find_bar.toggle_panel(self.selected_text(), True)

    def go_to_line(self, number: int) -> None:
        """Select a line of the left poem (0 is the title)."""
        self.area.focus_line(self.sheet, number)

    def cursor_state(self) -> tuple[int, bool]:
        """The place of the cursor in the left sheet and whether its text has the keyboard."""
        return self.sheet.cursor_state()

    def restore_cursor(self, position: int) -> None:
        """Put the cursor of the left sheet back."""
        self.sheet.restore_cursor(position)

    def focus_text(self) -> None:
        """Give the keyboard to the text of the left sheet."""
        self.sheet.focus_text()

    def selected_text(self) -> str:
        """Return the selected text of the active sheet."""
        return self.active_sheet().selected_text()

    def _copy_poem(self) -> None:
        """Copy the poem of the sheet the cursor was in last, whatever is selected in it."""
        copy_text_with_toast(self, self.active_sheet().current_poem().plain_text, "Стих скопирован")

    def _open_externally(self) -> None:
        """Save the poem of the active sheet and open its file in the default program."""
        path = self.active_sheet().path
        if path is None:
            show_toast(self, "У стиха ещё нет файла", ToastKind.WARNING)
        elif self.commit():
            open_with_toast(self, path)

    def _print_poem(self) -> None:
        """Print the poem of the sheet the cursor was in last."""
        source = self.active_sheet().print_source()
        if source is not None:
            print_files(self, [source])

    def refresh_spelling(self) -> None:
        """Underline again, after the dictionary loaded or the check was switched."""
        for sheet in self.sheets():
            sheet.body_edit.highlighter.rehighlight()
            sheet.refresh_errors()

    def _step_zoom(self, direction: int) -> None:
        self.area.step_zoom(direction)

    def _reset_zoom(self) -> None:
        self.area.reset_zoom()

    def _connect_sheet(self, sheet: PoemSheet) -> None:
        sheet.saved.connect(self.saved)
        sheet.renamed.connect(self.renamed)
        sheet.status_message.connect(self.status_message)
        sheet.focused.connect(self._activate)
        sheet.errors_changed.connect(partial(self._on_errors, sheet))
        sheet.language_changed.connect(partial(self._on_language, sheet))
        sheet.state_changed.connect(self._show_state)
        sheet.selection_changed.connect(partial(self._show_selection, sheet))
        sheet.edited.connect(self.find_bar.refresh)
        sheet.edited.connect(partial(self._schedule_statistics, sheet))
        sheet.text_shown.connect(self.find_bar.refresh)
        sheet.text_shown.connect(partial(self._schedule_statistics, sheet))
        if spell_checker.is_ready:
            sheet.body_edit.highlighter.rehighlight()

    def _on_language(self, sheet: PoemSheet, language: str) -> None:
        if sheet is self.sheet:
            self.area.show_language(language)

    def _on_errors(self, sheet: PoemSheet, count: int) -> None:
        sheet.header.error_badge.set_count(count)
        if sheet is self.sheet:
            self.area.error_badge.set_count(count)
            self.errors_changed.emit(sheet.path, count)
        if self.spelling.isVisible():
            self.spelling.refresh()

    def _activate(self, sheet: PoemSheet) -> None:
        if not is_alive(sheet.body_edit):
            sheet = self.sheet
        if sheet is not self._active:
            self._active = sheet
            self.format_bar.set_sheet(sheet)
        else:
            self.format_bar.refresh()
        self.find_bar.refresh()
        self._show_state()
        self._schedule_statistics(sheet)

    def _show_state(self) -> None:
        self.area.state_label.setText(self.sheet.state_text)
        self.compare.area.state_label.setText("" if self._active is self.sheet else self._active.state_text)

    def _show_selection(self, sheet: PoemSheet) -> None:
        area = self.area if sheet is self.sheet else self.compare.area
        area.show_selection(*sheet.selected_line_counts())
        self._schedule_statistics(sheet)

    def _schedule_statistics(self, sheet: PoemSheet) -> None:
        """Debounce the counts while the user edits or changes the selection."""
        self._statistics_sheet = sheet
        self._statistics_timer.start()

    def _show_statistics(self) -> None:
        """Show statistics for the changed poem, or for its selected fragment."""
        sheet, self._statistics_sheet = self._statistics_sheet, None
        if sheet is None:
            return
        area = self.area if sheet is self.sheet else self.compare.area
        if not is_alive(sheet.body_edit):
            area.show_statistics("", "")
            return
        text = sheet.body_edit.toPlainText()
        if not text.strip():
            area.show_statistics("", "")
            return
        whole = text_statistics(text)
        selected_text = sheet.selected_text()
        if selected_text:
            selected = text_statistics(selected_text)
            summary = (
                f"Выделение: Строк: {selected.lines} · Слов: {selected.words} · "
                f"Символов: {selected.characters}"
            )
            details = (
                "Выделено\n"
                f"{_statistics_details(selected)}\n\n"
                "Весь текст\n"
                f"{_statistics_details(whole)}"
            )
        else:
            summary = f"Строк: {whole.lines} · Слов: {whole.words} · Символов: {whole.characters}"
            details = "Весь текст\n" + _statistics_details(whole)
        area.show_statistics(summary, details)

    def _reveal(self, sheet: PoemSheet) -> None:
        area = self.area if sheet is self.sheet else self.compare.area
        area.reveal_cursor(sheet)

    def _choose_file(self) -> None:
        start = str(self.sheet.path.parent if self.sheet.path else self.root)
        filename, _ = QFileDialog.getOpenFileName(self, "Открыть файл", start, _OPEN_FILTER)
        if filename:
            self.open_document(Path(filename))

    def _save_active(self) -> None:
        self.active_sheet().save_with_rename()

    def _escape(self) -> None:
        if self.spelling.isVisible():
            self.spelling.close_panel()
        elif self.find_bar.isVisible():
            self.find_bar.hide()
        else:
            self.close_compare()

    def _on_sync_toggled(self, checked: bool) -> None:
        config.set("sync_file_name", checked)
        self._update_sync_tooltip()

    def _update_sync_tooltip(self) -> None:
        self._sync_button.setToolTip(
            f"Имя файла по заголовку: {'включено' if self._sync_button.isChecked() else 'выключено'}"
        )
