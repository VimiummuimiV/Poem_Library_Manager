"""The library screen: a file manager tree of poems next to the poem editor."""

from functools import partial
from pathlib import Path

from PyQt6.QtCore import QTimer, Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QApplication,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMenu,
    QMessageBox,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from components.elided_label import ElidedLabel
from components.hotkeys import CONTROL, add_hotkey
from components.icon_button import IconButton, load_icon
from components.progress_indicator import ProgressIndicator
from components.scroll_edge_button import ScrollEdgeButton
from core.models import PoemDocument
from core.state import collection_sources
from core.state.library_session import LibrarySession
from core.state.ui_state import get_library_root, ui_state
from core.storage.collection_files import is_collection
from core.storage.docx_files import free_parsed_documents
from core.storage.library_files import LibraryStamps
from core.storage.library_index import LibraryIndex, moved_path
from core.storage.numbering import name_part, retitle_to_name
from core.storage.poem_files import POEM_SUFFIX, read_poem
from core.storage.session_edits import session_edits
from core.text.search import SearchResults
from core.text.spelling import spell_checker
from core.workers.duplicate_worker import DuplicateWorker
from core.workers.index_worker import READING_STATUS, IndexWorker
from helpers.files import move_to_trash
from helpers.lifetime import run_after_delay
from settings.config import config
from ui.library.collection_view import CollectionView
from ui.library.library_archive import LibraryArchiveMixin
from ui.library.library_batch import LibraryBatchMixin
from ui.library.library_compare import LibraryCompareMixin
from ui.library.library_disk import LibraryDiskMixin
from ui.library.library_indexing import LibraryIndexingMixin
from ui.library.library_order import LibraryOrderMixin
from ui.library.library_print import LibraryPrintMixin
from ui.library.library_session import LibrarySessionMixin
from ui.library.tree.library_tree import LibraryTree
from ui.library.editor.poem_editor import PoemEditor

_TREE_PANEL_WIDTH = 320

_INDEX_DELAY_MS = 300
_DISK_WATCH_MS = 4000
_COLLAPSE_ALL = ("fill/arrow-up-double-fill.svg", "Свернуть все папки")
_EXPAND_ALL = ("fill/arrow-down-double-fill.svg", "Развернуть все папки")


class LibraryPage(
    LibraryIndexingMixin,
    LibraryCompareMixin,
    LibraryDiskMixin,
    LibraryBatchMixin,
    LibraryOrderMixin,
    LibraryPrintMixin,
    LibraryArchiveMixin,
    LibrarySessionMixin,
    QWidget,
):
    """Browse, edit and tidy up the poems; duplicates are counted in the tree and compared side by side."""

    status_message = pyqtSignal(str, object)
    batch_finished = pyqtSignal(object)
    edits_changed = pyqtSignal()  # a poem was saved, or a file edited elsewhere was noted for the session

    def __init__(self, parent=None):
        super().__init__(parent)
        self.index = LibraryIndex()
        self.disk_stamps = LibraryStamps({}, frozenset())
        self.content_before: dict[Path, tuple[str, str]] = {}  # of the files written elsewhere, until they are read
        self.disk_timer = QTimer(self)
        self.disk_timer.setInterval(_DISK_WATCH_MS)
        self.index_worker: IndexWorker | None = None
        self.index_stale = False
        self.duplicate_worker: DuplicateWorker | None = None
        self.retired_workers: list[DuplicateWorker] = []  # asked to stop, still finishing their last comparison
        self.index_timer = QTimer(self)
        self.index_timer.setSingleShot(True)
        self.index_timer.setInterval(_INDEX_DELAY_MS)
        self.index_timer.timeout.connect(self.build_index)
        self.duplicates_requested = False  # the user searched by hand, so the search is kept up for this session
        self._root = Path()
        self.pending_session: LibrarySession | None = None  # the view to restore once the page is shown

        open_button = IconButton("fill/folder-open-fill.svg", "Открыть папку библиотеки")
        self._path_label = ElidedLabel()
        self._count_label = QLabel()
        self._count_label.setObjectName("mutedLabel")
        self._count_label.setToolTip("Всего стихов в библиотеке, без сборников")
        new_folder_button = IconButton("fill/folder-add-fill.svg", "Новая папка")
        new_poem_button = IconButton("fill/file-add-fill.svg", "Новое стихотворение")
        self._script_button = IconButton(
            "fill/translate-fill.svg", "Кириллица и латиница: выделить или транслитерировать"
        )
        self._fold_button = IconButton(*_EXPAND_ALL)
        self._duplicates_button = IconButton("fill/file-copy-fill.svg", "Дубликаты: найти или искать автоматически")
        archive_button = IconButton("line/archive-line.svg", "Перенос библиотеки: экспорт и импорт ZIP")
        self._script_actions = []
        self.progress_indicator = ProgressIndicator()
        self.index_progress_title = READING_STATUS
        self.tree = LibraryTree()
        self.editor = PoemEditor()
        self.collection_view = CollectionView()
        self._views = QStackedWidget()
        self._views.addWidget(self.editor)
        self._views.addWidget(self.collection_view)
        script_menu = QMenu(self._script_button)
        self._script_actions.extend(
            (
                script_menu.addAction(
                    load_icon("fill/check-fill.svg"),
                    "Выделить все на кириллице",
                    partial(self.select_language, "Cyrillic"),
                ),
                script_menu.addAction(
                    load_icon("fill/check-fill.svg"),
                    "Выделить все на латинице",
                    partial(self.select_language, "Latin"),
                ),
            )
        )
        script_menu.addSeparator()
        self._script_actions.extend(
            (
                script_menu.addAction(
                    load_icon("fill/translate-2-fill.svg"),
                    "Всё с кириллицы → в латиницу",
                    partial(self.convert_language, "Cyrillic"),
                ),
                script_menu.addAction(
                    load_icon("fill/translate-2-fill.svg"),
                    "Всё с латиницы → в кириллицу",
                    partial(self.convert_language, "Latin"),
                ),
            )
        )
        self._script_button.set_instant_menu(script_menu)
        archive_menu = QMenu(archive_button)
        self._export_action = archive_menu.addAction(
            load_icon("line/upload-line.svg"), "Экспорт библиотеки в ZIP…", self.export_archive
        )
        archive_menu.addAction(load_icon("line/download-line.svg"), "Импорт библиотеки из ZIP…", self.import_archive)
        archive_button.set_instant_menu(archive_menu)
        duplicates_menu = QMenu(self._duplicates_button)
        self._find_duplicates_action = duplicates_menu.addAction(
            load_icon("fill/search-fill.svg"), "Найти дубликаты", self.search_duplicates
        )
        auto_action = duplicates_menu.addAction("Искать автоматически при запуске и после изменений")
        self._auto_duplicates_action = auto_action
        auto_action.setCheckable(True)
        auto_action.setChecked(config.get("auto_duplicates"))
        auto_action.toggled.connect(self.set_auto_duplicates)
        self._duplicates_button.set_instant_menu(duplicates_menu)

        header_layout = QHBoxLayout()
        for button in (
            new_folder_button,
            new_poem_button,
            self._script_button,
            self._duplicates_button,
            archive_button,
            self._fold_button,
        ):
            header_layout.addWidget(button)
        header_layout.addStretch()
        header_layout.addWidget(self._count_label)
        path_layout = QHBoxLayout()
        path_layout.addWidget(open_button)
        path_layout.addWidget(self._path_label, 1)
        path_layout.addWidget(ScrollEdgeButton(self.tree.verticalScrollBar()))
        tree_layout = QVBoxLayout()
        tree_layout.setContentsMargins(0, 0, 0, 0)
        tree_layout.addLayout(header_layout)
        tree_layout.addLayout(path_layout)
        tree_layout.addWidget(self.progress_indicator)
        tree_layout.addWidget(self.tree, 1)
        self.tree_panel = QWidget()
        self.tree_panel.setLayout(tree_layout)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.addWidget(self.tree_panel)
        self.splitter.addWidget(self._views)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setSizes([_TREE_PANEL_WIDTH, _TREE_PANEL_WIDTH * 2])
        main_layout = QVBoxLayout(self)
        main_layout.addWidget(self.splitter)

        self.tree.library.poem_count_changed.connect(self._show_poem_count)
        self._show_poem_count(0)
        open_button.clicked.connect(self._choose_root)
        new_folder_button.clicked.connect(self.tree.create_folder_here)
        new_poem_button.clicked.connect(self.tree.create_poem_here)
        self._fold_button.clicked.connect(self._toggle_folds)
        # one signal per folder fires while all of them fold: the button is updated once, not for each
        self._fold_timer = QTimer(self)
        self._fold_timer.setSingleShot(True)
        self._fold_timer.timeout.connect(self._update_fold_button)
        for signal in (
            self.tree.expanded,
            self.tree.collapsed,
            self.tree.library.modelReset,
            self.tree.library.rowsRemoved,
        ):
            signal.connect(self._fold_timer.start)
        self.set_poem_actions_enabled(False)
        self.tree.file_selected.connect(self.open_file)
        self.tree.entry_moved.connect(self._on_entry_moved)
        self.tree.entry_deleted.connect(self._on_entry_deleted)
        self.tree.deletion_finished.connect(self._on_deletion_finished)
        self.tree.compare_requested.connect(self.show_compare)
        self.tree.batch_requested.connect(self.run_batch)
        self.tree.number_requested.connect(self.change_number)
        self.tree.number_taken.connect(self.take_number)
        self.tree.order_requested.connect(self.order_folder)
        self.tree.collection_requested.connect(self.create_collection)
        self.tree.print_requested.connect(self.print_entries)
        self.tree.external_open_requested.connect(self.open_externally)
        self.tree.collection_export_requested.connect(self.export_collection)
        self.editor.collection_requested.connect(self.show_collection)
        self.editor.batch_requested.connect(self.run_batch_on_file)
        self.collection_view.close_requested.connect(self.show_editor)
        self.collection_view.tree_toggle_requested.connect(self._toggle_tree)
        self.editor.tree_toggle_requested.connect(self._toggle_tree)
        add_hotkey(self, CONTROL, Qt.Key.Key_E, self._toggle_tree, window_wide=True)
        self.collection_view.edit_requested.connect(self.edit_collection)
        self.collection_view.rebuild_requested.connect(self.rebuild_collection)
        self.collection_view.export_requested.connect(self.export_collection)
        self.collection_view.source_requested.connect(self.open_file)
        self.editor.saved.connect(self._on_saved)
        self.editor.renamed.connect(self._on_editor_renamed)
        self.editor.errors_changed.connect(self._on_errors_changed)
        self.tree.spelling_requested.connect(self.show_spelling)
        self.tree.compare_toggled.connect(self.toggle_compare)
        self.editor.current_changed.connect(self._on_current_changed)
        self.editor.file_requested.connect(self._create_poem_for_typing)
        self.editor.file_emptied.connect(self._discard_unwritten_poem, Qt.ConnectionType.QueuedConnection)
        self.editor.compare_requested.connect(self.toggle_compare)
        self.editor.status_message.connect(self.status_message)
        self.editor.find_bar.replace_everywhere_requested.connect(self.replace_everywhere)
        self.editor.compare.delete_requested.connect(self.delete_copy)
        self.editor.compare.bulk_delete_requested.connect(self.delete_group)
        self.editor.compare.promote_requested.connect(self.promote_copy)
        QApplication.instance().applicationStateChanged.connect(self._on_application_state)

        self.set_root(get_library_root())
        self.restore_session()
        self.disk_timer.timeout.connect(self.watch_disk)
        self.disk_timer.start()

    def showEvent(self, event):
        """Bring the scroll places and the keyboard back when the page is shown for the first time."""
        super().showEvent(event)
        if self.pending_session is not None:
            run_after_delay(self, 0, self.restore_view)

    def set_root(self, root: Path) -> None:
        """Show another library folder."""
        root.mkdir(parents=True, exist_ok=True)
        self._root = root
        self._path_label.set_full_text(str(root))
        spell_checker.use_library(root)
        self.editor.set_root(root)
        self.tree.set_root(root)
        self.rebuild_index()

    def show_folder(self, folder: Path) -> None:
        """Remember and open a folder, unless the user cancels leaving the open poem."""
        if folder == self._root:
            self.reload()
            return
        if not self.editor.commit():
            return
        self.editor.close_path(self._root)
        ui_state.set("library_root", str(folder))
        self.set_root(folder)

    def reload(self) -> None:
        """Read the folder again and look for duplicates, for example after an export."""
        self.tree.refresh()
        self.rebuild_index()

    def open_and_reveal(self, path: Path) -> None:
        """Open a poem and show its place in the tree: its folders expand and its row scrolls to the middle."""
        self.tree.select_path(path, silent=True)  # first: the folders open even when the poem does not
        self.open_result(path, 1)
        run_after_delay(
            self, 0, partial(self.tree.select_path, path, silent=True)
        )  # again, once the page has its final size

    def reload_after_edits_elsewhere(self) -> None:
        """Read the tree, the open files and the duplicates again after files were edited in the review."""
        if self.editor.current_path is not None and not self.editor.current_path.exists():
            self.editor.close_path(self.editor.current_path)
        self.reload()
        self.editor.reload()

    def search(self, query: str, smart: bool) -> SearchResults:
        """Search every poem of the library."""
        hits, total = self.index.search(query, smart)
        for hit in hits:
            hit.copy_count = len(self.index.matches(hit.path))
        return SearchResults(hits, total, self._root)

    def open_result(self, path: Path, line: int) -> None:
        """Open a poem found by the search and select the line that matched."""
        if not self.editor.open_document(path):
            return
        self.show_editor()
        self.tree.select_path(path, silent=True)
        self.editor.go_to_line(line)

    @property
    def root(self) -> Path:
        """The folder of the library."""
        return self._root

    def reading_list(self) -> tuple[list[Path], Path | None]:
        """The poems in the order of the tree and the one open in the editor; the open poem is saved first, None when
        it cannot be.
        """
        if not self.commit():
            return [], None
        opened = self.editor.current_path if self._views.currentWidget() is self.editor else None
        return self.tree.library.poem_paths(), opened

    def show_editor(self) -> None:
        """Show the poem editor and mark its file in the tree."""
        self._views.setCurrentWidget(self.editor)
        self.tree.library.set_open_path(self.editor.current_path)

    def show_collection(self, path: Path) -> None:
        """Show a collection for reading."""
        error = self.collection_view.load(path)
        if error:
            QMessageBox.critical(self, "Не удалось открыть сборник", error)
            return
        self._views.setCurrentWidget(self.collection_view)
        self.tree.library.set_open_path(path)

    def apply_moves(self, moves: list[tuple[Path, Path]]) -> None:
        """Follow renamed and moved files everywhere; files may have exchanged their names."""
        if not moves:
            return
        selected = self.tree.selected_paths()
        self.editor.relocate(moves)
        session_edits.moved(moves)
        self.index.move(moves)
        collection_sources.relocate(moves)
        if self.collection_view.path is not None:
            self.collection_view.path = moved_path(self.collection_view.path, moves)
        self.tree.refresh(moves)
        if selected:
            self.tree.select_files([moved_path(path, moves) for path in selected], focus=False)
        is_reading = self._views.currentWidget() is self.collection_view
        self.tree.library.set_open_path(self.collection_view.path if is_reading else self.editor.current_path)
        self.apply_index()
        self.remember_disk_state()

    def _show_poem_count(self, count: int) -> None:
        self._count_label.setText(f"Стихов: {count}")

    def selected_text(self) -> str:
        """Return the text selected in the editor."""
        return self.editor.selected_text()

    def refresh_spelling(self) -> None:
        """Underline misspelled words once the dictionary is loaded."""
        self.editor.refresh_spelling()

    def _toggle_tree(self) -> None:
        """Hide the file tree to give the sheets its width, or show it again."""
        self.tree_panel.setHidden(not self.tree_panel.isHidden())
        self.update_tree_buttons()

    def update_tree_buttons(self) -> None:
        """Show the buttons of both views what their next click does."""
        tree_shown = not self.tree_panel.isHidden()
        self.editor.show_tree_state(tree_shown)
        self.collection_view.show_tree_state(tree_shown)

    def _toggle_folds(self) -> None:
        """Collapse every folder when one is open, else expand them all."""
        if self.tree.has_expanded_folder():
            self.tree.collapseAll()
        else:
            self.tree.expandAll()

    def _update_fold_button(self) -> None:
        """Show the action the next click does."""
        icon_name, tooltip = _COLLAPSE_ALL if self.tree.has_expanded_folder() else _EXPAND_ALL
        self._fold_button.set_icon_name(icon_name, tooltip)

    def set_poem_actions_enabled(self, enabled: bool) -> None:
        """Enable actions that require at least one poem in the library."""
        self._script_button.setEnabled(enabled)
        self._duplicates_button.setEnabled(enabled)
        self._fold_button.setEnabled(enabled)
        self._export_action.setEnabled(enabled)
        self._find_duplicates_action.setEnabled(enabled)
        self._auto_duplicates_action.setEnabled(enabled)
        for action in self._script_actions:
            action.setEnabled(enabled)

    def show_spelling(self, path: Path) -> None:
        """Show the spelling pane of a poem, opening the poem first; a click on the badge of the open poem hides it."""
        if path == self.editor.current_path:
            self.editor.toggle_spelling()
            return
        self.open_file(path)
        if path == self.editor.current_path:
            self.editor.open_spelling()  # the pane may still be open for the previous poem, as the left sheet is reused

    def refresh_open_entries(self) -> None:
        """Index the open files again."""
        for sheet in self.editor.sheets():
            if sheet.path is not None and sheet.path.is_relative_to(self._root):
                self.index.set_poem(sheet.path, sheet.current_poem())

    def commit(self) -> bool:
        """Save (or ask about) unsaved changes; returns False when the user cancelled."""
        return self.editor.commit()

    def _choose_root(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Открыть папку библиотеки", str(self._root))
        if folder:
            self.show_folder(Path(folder))

    def open_file(self, path: Path) -> None:
        if is_collection(path):
            self.show_collection(path)
        elif self.editor.open_document(path):
            self.show_editor()
            self.tree.show_open(path)
        else:
            self.tree.select_path(self.editor.current_path, silent=True)

    def _on_errors_changed(self, path: Path | None, count: int) -> None:
        """Show the misspelled words of the open poem as they are now, and of the others as indexed."""
        counts = self.index.error_counts()
        if path is not None:
            counts[path] = count
        self.tree.library.set_errors(counts)

    def _create_poem_for_typing(self) -> None:
        """The blank sheet got its first text: make the poem file for it in the selected folder."""
        path = self.tree.make_poem(self.tree.current_folder())
        if path is not None:
            self.tree.select_path(path, silent=True)
            self.editor.attach_new_file(path)

    def _discard_unwritten_poem(self) -> None:
        """The poem made by typing is empty again: delete its file, without a trace when it never held text, else to
        the trash.
        """
        sheet = self.editor.sheet
        path = sheet.path
        if path is None or not sheet.is_unwritten():
            return
        if self._holds_text(path) and not move_to_trash(path):
            QMessageBox.critical(self, "Не удалось удалить", str(path))
            return
        path.unlink(missing_ok=True)
        self._on_entry_deleted(path)
        if path.parent != self._root:
            self.tree.select_path(path.parent, silent=True)  # the next poem typed goes to the same folder

    @staticmethod
    def _holds_text(path: Path) -> bool:
        try:
            poem = read_poem(path)
        except Exception:  # a file that cannot be read may hold anything
            return True
        return bool(poem.title) or any(line.text for line in poem.lines)

    def _on_current_changed(self) -> None:
        self.tree.library.set_open_path(self.editor.current_path)
        self.show_copies_of_open_poem()  # the marks of the whole library did not change with the open poem

    def _on_saved(self, path: Path, poem: PoemDocument) -> None:
        if path.is_relative_to(self._root):
            self.index.set_poem(path, poem)
            self.apply_index()
        self.edits_changed.emit()

    def _on_entry_moved(self, old: Path, new: Path) -> None:
        self.apply_renames([(old, new)])

    def apply_renames(self, moves: list[tuple[Path, Path]]) -> None:
        """Follow renamed files, and give the poems the titles of their new names while the title follows the name."""
        titles = self._retitle(moves)
        self.apply_moves(moves)
        for path, title in titles.items():
            self.editor.show_title(path, title)

    def _retitle(self, moves: list[tuple[Path, Path]]) -> dict[Path, str]:
        """Write the title of the new name into each renamed poem; returns the new titles."""
        if not config.get("sync_file_name"):
            return {}
        renamed = [
            new
            for old, new in moves
            if name_part(old.stem) != name_part(new.stem) and new.suffix.lower() == POEM_SUFFIX
        ]
        titles: dict[Path, str] = {}
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            for count, path in enumerate(renamed, 1):
                if not is_collection(path) and (poem := retitle_to_name(path)) is not None:
                    self.index.set_poem(path, poem)
                    titles[path] = poem.title
                free_parsed_documents(count)
        finally:
            QApplication.restoreOverrideCursor()
        return titles

    def _on_entry_deleted(self, path: Path) -> None:
        self.index.remove(path)
        self.editor.close_path(path)
        shown = self.collection_view.path
        if shown is not None and shown.is_relative_to(path):
            self.show_editor()
        self.tree.refresh()
        self.apply_index()

    def _on_deletion_finished(self, neighbor: Path | None) -> None:
        """Continue from the row above the deleted ones: it opens when the open poem went away, else it is only marked.
        """
        if neighbor is None:
            return
        if self.editor.current_path is None and neighbor.is_file():
            self.open_file(neighbor)
        else:
            self.tree.select_path(neighbor, silent=True)

    def _on_editor_renamed(self, old: Path, new: Path) -> None:
        self.apply_moves([(old, new)])

    def _on_application_state(self, state: Qt.ApplicationState) -> None:
        """Pick up what other programs did while the user was away."""
        if state == Qt.ApplicationState.ApplicationActive:
            self.tree.refresh()  # empty folders too, which hold no poem to notice them by
            self.check_disk_changes()
