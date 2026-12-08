"""The poem editor: toolbars, the open sheet and, beside it, the duplicates being compared."""
from functools import partial
from pathlib import Path

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import QFileDialog, QHBoxLayout, QSplitter, QVBoxLayout, QWidget

from components.badge_button import BadgeButton
from components.icon_button import IconButton
from components.zoom_shortcuts import add_zoom_shortcuts
from core.storage.collection_files import is_collection
from core.storage.poem_files import POEM_SUFFIX, TEXT_SUFFIX
from core.text.spelling import spell_checker
from helpers.lifetime import is_alive
from settings.config import config
from themes.theme import theme_manager
from ui.library.editor.compare_panel import ComparePanel
from ui.library.editor.find_bar import FindBar
from ui.library.editor.format_bar import FormatBar
from ui.library.sheet.poem_sheet import PoemSheet
from ui.library.sheet.sheet_area import SheetArea
from ui.library.editor.spelling_panel import SpellingPanel

_OPEN_FILTER = "Стихи (*.docx *.txt);;Word (*.docx);;Текст (*.txt)"
_SAVE_FILTER = "Word (*.docx);;Текст (*.txt)"


class PoemEditor(QWidget):
    """The primary sheet on the left and the optional compare panel on the right."""

    saved = pyqtSignal(object, object)
    renamed = pyqtSignal(object, object)
    current_changed = pyqtSignal()
    compare_requested = pyqtSignal()
    collection_requested = pyqtSignal(object)
    status_message = pyqtSignal(str)
    errors_changed = pyqtSignal(object, int)
    file_requested = pyqtSignal()
    file_emptied = pyqtSignal()
    batch_requested = pyqtSignal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.root = Path()
        self.sheet = PoemSheet()
        self._active = self.sheet
        self._zoom_before_compare = 0

        new_button = IconButton("line/file-add-line.svg", "Закрыть файл и открыть пустой лист (Ctrl+N)")
        open_button = IconButton("line/file-edit-line.svg", "Открыть файл DOCX или TXT (Ctrl+O)")
        self._save_button = IconButton("line/save-line.svg", "Сохранить (Ctrl+S)")
        self._save_as_button = IconButton("line/save-3-line.svg", "Сохранить как…")
        find_button = IconButton("line/search-line.svg", "Найти в стихе (Ctrl+F)")
        replace_button = IconButton("line/find-replace-line.svg", "Найти и заменить (Ctrl+H)")
        self._sync_button = IconButton("line/link-m-line.svg", "", checkable=True)
        self._autosave_button = IconButton("line/timer-line.svg", "", checkable=True)
        self._paper_button = IconButton("line/contrast-2-line.svg", "Тёмный лист (в тёмной теме)", checkable=True)
        self._copies_button = BadgeButton(
            "line/file-copy-line.svg", "Дубликатов: {count}. Сравнить", "duplicateBadge", "duplicate"
        )
        self.format_bar = FormatBar(self.refresh_spelling)
        self.find_bar = FindBar(self.active_sheet)
        self.area = SheetArea("editor_zoom")
        self.compare = ComparePanel(self._connect_sheet)
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.addWidget(self.area)
        self.splitter.addWidget(self.compare)
        self.area.add_status_widget(self._copies_button)
        self.area.link_zoom(self.compare.area)  # the scrolling cannot be linked: there may be several duplicates
        self.spelling = SpellingPanel()

        file_layout = QHBoxLayout()
        for button in (new_button, open_button, self._save_button, self._save_as_button, find_button, replace_button,
                       self._sync_button, self._autosave_button, self._paper_button):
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
        self._autosave_button.setChecked(config.get("autosave"))
        self._update_toggle_tooltips()
        self._update_buttons()
        self._update_paper_button()

        new_button.clicked.connect(self.close_document)
        open_button.clicked.connect(self._choose_file)
        self._save_button.clicked.connect(self._save_active)
        self._save_as_button.clicked.connect(self._save_as)
        find_button.clicked.connect(self.toggle_find)
        replace_button.clicked.connect(self.toggle_replace)
        self._sync_button.toggled.connect(self._on_sync_toggled)
        self._autosave_button.toggled.connect(self._on_autosave_toggled)
        self._copies_button.clicked.connect(self.compare_requested)
        self.format_bar.batch_requested.connect(self.batch_requested)
        self.find_bar.reveal_requested.connect(self._reveal)
        self.compare.close_requested.connect(self.close_compare)
        self.compare.spelling_requested.connect(self.toggle_spelling)
        self.area.error_badge.clicked.connect(lambda: self.toggle_spelling(self.sheet))
        self.spelling.reveal_requested.connect(self._reveal)
        self.spelling.dictionary_changed.connect(self.refresh_spelling)
        self._paper_button.toggled.connect(self._on_paper_toggled)
        theme_manager.theme_changed.connect(self._update_paper_button)
        add_zoom_shortcuts(self, self._step_zoom, self._reset_zoom)
        QShortcut(QKeySequence.StandardKey.Save, self, self._save_active)
        QShortcut(QKeySequence.StandardKey.Open, self, self._choose_file)
        QShortcut(QKeySequence.StandardKey.New, self, self.close_document)
        QShortcut(QKeySequence.StandardKey.Find, self, self.toggle_find)
        QShortcut(QKeySequence("Ctrl+H"), self, self.toggle_replace)
        QShortcut(QKeySequence(Qt.Key.Key_F7), self, self.toggle_spelling)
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

    def relocate(self, old: Path, new: Path) -> None:
        """Follow open files that were moved or renamed."""
        for sheet in self.sheets():
            sheet.relocate(old, new)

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
        self._update_buttons()

    def close_document(self) -> None:
        """Close the open poem (saving its changes) and show the blank sheet, where typing makes a new file."""
        if self.commit():
            self._show_blank()
            self._update_buttons()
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
        """Open the spelling pane for a sheet (the active one by default), or close it when it is open for that sheet."""
        self.spelling.toggle_panel(sheet or self._active)

    def toggle_find(self) -> None:
        """Show or hide the search in the open poem."""
        self.find_bar.toggle_panel(self.selected_text(), False)

    def toggle_replace(self) -> None:
        """Show or hide find and replace."""
        self.find_bar.toggle_panel(self.selected_text(), True)

    def go_to_line(self, number: int) -> None:
        """Select a line of the left poem (0 is the title)."""
        self.area.focus_line(self.sheet, number)

    def selected_text(self) -> str:
        """Return the selected text of the active sheet."""
        return self._active.selected_text()

    def refresh_spelling(self) -> None:
        """Underline again, after the dictionary loaded or the check was switched."""
        for sheet in self.sheets():
            sheet.body_edit.highlighter.rehighlight()
            sheet.refresh_errors()

    def _step_zoom(self, direction: int) -> None:
        self.area.step_zoom(direction)

    def _reset_zoom(self) -> None:
        self.area.reset_zoom()

    def _on_paper_toggled(self, checked: bool) -> None:
        if theme_manager.name == "dark" and checked != config.get("dark_paper"):
            theme_manager.set_dark_paper(checked)

    def _update_paper_button(self) -> None:
        is_dark = theme_manager.name == "dark"
        self._paper_button.setEnabled(is_dark)
        self._paper_button.setChecked(is_dark and config.get("dark_paper"))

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
        sheet.text_shown.connect(self.find_bar.refresh)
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
        self._update_buttons()

    def _show_state(self) -> None:
        self.area.state_label.setText(self.sheet.state_text)
        self.compare.area.state_label.setText("" if self._active is self.sheet else self._active.state_text)

    def _show_selection(self, sheet: PoemSheet) -> None:
        area = self.area if sheet is self.sheet else self.compare.area
        area.show_selection(*sheet.selected_line_counts())

    def _update_buttons(self) -> None:
        for button in (self._save_button, self._save_as_button):
            button.setEnabled(self._active.path is not None)

    def _reveal(self, sheet: PoemSheet) -> None:
        area = self.area if sheet is self.sheet else self.compare.area
        area.reveal_cursor(sheet)

    def _choose_file(self) -> None:
        start = str(self.sheet.path.parent if self.sheet.path else self.root)
        filename, _ = QFileDialog.getOpenFileName(self, "Открыть файл", start, _OPEN_FILTER)
        if filename:
            self.open_document(Path(filename))

    def _save_active(self) -> None:
        self._active.save_with_rename()

    def _save_as(self) -> None:
        sheet = self._active
        if sheet.path is None:
            return
        filename, _ = QFileDialog.getSaveFileName(self, "Сохранить как", str(sheet.path), _SAVE_FILTER)
        if not filename:
            return
        path = Path(filename)
        if path.suffix.lower() not in (POEM_SUFFIX, TEXT_SUFFIX):
            path = path.with_name(path.name + POEM_SUFFIX)
        if sheet.save_as(path):
            self.close_compare()
            self.sheet.load(path)
            self.current_changed.emit()

    def _escape(self) -> None:
        if self.spelling.isVisible():
            self.spelling.close_panel()
        elif self.find_bar.isVisible():
            self.find_bar.hide()
        else:
            self.close_compare()

    def _on_sync_toggled(self, checked: bool) -> None:
        config.set("sync_file_name", checked)
        self._update_toggle_tooltips()

    def _on_autosave_toggled(self, checked: bool) -> None:
        config.set("autosave", checked)
        self._update_toggle_tooltips()
        for sheet in self.sheets():
            sheet.update_autosave()

    def _update_toggle_tooltips(self) -> None:
        self._sync_button.setToolTip(
            f"Имя файла по заголовку: {'включено' if self._sync_button.isChecked() else 'выключено'}"
        )
        self._autosave_button.setToolTip(
            f"Автосохранение: {'включено' if self._autosave_button.isChecked() else 'выключено'}"
        )
