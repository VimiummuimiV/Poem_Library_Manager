"""The library screen: a file manager tree of exported poems next to the poem editor."""
from pathlib import Path

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QFileDialog, QHBoxLayout, QLabel, QSplitter, QVBoxLayout, QWidget

from components.elided_label import ElidedLabel
from components.icon_button import IconButton
from core.state.ui_state import get_library_root, ui_state
from core.storage.docx_files import PoemDocument
from core.storage.library_index import LibraryIndex
from core.text.search import SearchResults
from core.workers.index_worker import IndexWorker
from ui.library.library_tree import LibraryTree
from ui.library.poem_editor import PoemEditor

_TREE_PANEL_WIDTH = 320


class LibraryPage(QWidget):
    """Browse, edit and tidy up the exported poems; duplicates are numbered in the tree."""

    status_message = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._index = LibraryIndex()
        self._index_worker: IndexWorker | None = None
        self._index_stale = False
        self._root = Path()

        self._open_button = IconButton("line/folder-open-line.svg", "Открыть папку библиотеки")
        self._path_label = ElidedLabel()
        self._new_folder_button = IconButton("line/folder-add-line.svg", "Новая папка")
        self._new_poem_button = IconButton("line/file-add-line.svg", "Новое стихотворение")
        self._collapse_button = IconButton("line/arrow-up-double-line.svg", "Свернуть все папки")
        self._index_label = QLabel()
        self._index_label.setObjectName("mutedLabel")
        self._tree = LibraryTree()
        self._editor = PoemEditor()

        header_layout = QHBoxLayout()
        header_layout.addWidget(self._open_button)
        header_layout.addWidget(self._path_label, 1)
        header_layout.addWidget(self._new_folder_button)
        header_layout.addWidget(self._new_poem_button)
        header_layout.addWidget(self._collapse_button)
        tree_layout = QVBoxLayout()
        tree_layout.setContentsMargins(0, 0, 0, 0)
        tree_layout.addLayout(header_layout)
        tree_layout.addWidget(self._index_label)
        tree_layout.addWidget(self._tree, 1)
        tree_panel = QWidget()
        tree_panel.setLayout(tree_layout)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(tree_panel)
        splitter.addWidget(self._editor)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([_TREE_PANEL_WIDTH, _TREE_PANEL_WIDTH * 2])
        main_layout = QVBoxLayout(self)
        main_layout.addWidget(splitter)

        self._open_button.clicked.connect(self._choose_root)
        self._new_folder_button.clicked.connect(self._tree.create_folder_here)
        self._new_poem_button.clicked.connect(self._tree.create_poem_here)
        self._collapse_button.clicked.connect(self._tree.collapseAll)
        self._tree.file_selected.connect(self._open_file)
        self._tree.entry_moved.connect(self._on_entry_moved)
        self._tree.entry_renamed.connect(self._on_entry_moved)
        self._tree.entry_deleted.connect(self._on_entry_deleted)
        self._tree.duplicate_jump_requested.connect(self._jump_to_duplicate)
        self._editor.saved.connect(self._on_saved)
        self._editor.renamed.connect(self._on_editor_renamed)
        self._editor.duplicate_jump_requested.connect(self._jump_from_editor)
        self._editor.status_message.connect(self.status_message)

        self.set_root(get_library_root())

    def set_root(self, root: Path) -> None:
        """Show another library folder."""
        root.mkdir(parents=True, exist_ok=True)
        self._root = root
        self._path_label.set_full_text(str(root))
        self._tree.set_root(root)
        self._rebuild_index()

    def reload(self) -> None:
        """Look for duplicates again, for example after an export."""
        self._rebuild_index()

    def search(self, query: str, smart: bool) -> SearchResults:
        """Search every poem of the library."""
        hits, total = self._index.search(query, smart)
        numbers = self._index.numbers()
        for hit in hits:
            hit.duplicate_number = numbers.get(hit.path, 0)
        return SearchResults(hits, total, self._root)

    def is_indexing(self) -> bool:
        """True while the index is still being built, so search results may be incomplete."""
        return self._index_worker is not None and self._index_worker.isRunning()

    def selected_text(self) -> str:
        """Return the text selected in the editor."""
        return self._editor.selected_text()

    def open_result(self, path: Path, line: int) -> None:
        """Open a poem found by the search and select the line that matched."""
        if not self._editor.open_document(path):
            return
        self._tree.select_path(path, silent=True)
        self._update_editor_duplicate()
        self._editor.go_to_line(line)

    def commit(self) -> bool:
        """Save (or ask about) unsaved changes; returns False when the user cancelled."""
        return self._editor.commit()

    def shutdown(self) -> None:
        """Stop the background work."""
        if self._index_worker is not None:
            self._index_worker.requestInterruption()
            self._index_worker.wait()

    def _choose_root(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Открыть папку библиотеки", str(self._root))
        if not folder or Path(folder) == self._root or not self._editor.commit():
            return
        self._editor.close_path(self._root)
        ui_state.set("library_root", folder)
        self.set_root(Path(folder))

    def _open_file(self, path: Path) -> None:
        if self._editor.open_document(path):
            self._update_editor_duplicate()
        else:
            self._tree.select_path(self._editor.current_path, silent=True)

    def _rebuild_index(self) -> None:
        if self._index_worker is not None and self._index_worker.isRunning():
            self._index_stale = True
            return
        self._index_worker = IndexWorker(self._root)
        self._index_worker.progress.connect(self._on_index_progress)
        self._index_worker.index_ready.connect(self._on_index_ready)
        self._index_worker.start()

    def _on_index_progress(self, done: int, total: int) -> None:
        self._index_label.setText(f"Поиск дубликатов: {done}/{total}")

    def _on_index_ready(self, entries: dict) -> None:
        self._index_worker.wait()
        if self._index_stale:
            self._index_stale = False
            self._rebuild_index()
            return
        self._index.replace(entries)
        self._apply_duplicates()

    def _apply_duplicates(self) -> None:
        self._tree.set_duplicate_numbers(self._index.numbers())
        groups = len(self._index.groups())
        self._index_label.setText(f"Групп дубликатов: {groups}" if groups else "Дубликатов не найдено")
        self._update_editor_duplicate()

    def _update_editor_duplicate(self) -> None:
        path = self._editor.current_path
        others = self._index.other_copies(path) if path else []
        self._editor.set_duplicate(self._index.numbers().get(path, 0) if path else 0, others[0] if others else None)

    def _on_saved(self, path: Path, poem: PoemDocument) -> None:
        self._index.set_poem(path, poem)
        self._apply_duplicates()

    def _on_entry_moved(self, old: Path, new: Path) -> None:
        self._index.move(old, new)
        self._editor.relocate(old, new)
        self._apply_duplicates()

    def _on_entry_deleted(self, path: Path) -> None:
        self._index.remove(path)
        self._editor.close_path(path)
        self._apply_duplicates()

    def _on_editor_renamed(self, old: Path, new: Path) -> None:
        self._index.move(old, new)
        self._apply_duplicates()
        self._tree.select_path(new, silent=True)

    def _jump_to_duplicate(self, path: Path) -> None:
        others = self._index.other_copies(path)
        if others:
            self._tree.select_path(others[0])

    def _jump_from_editor(self) -> None:
        if self._editor.current_path is not None:
            self._jump_to_duplicate(self._editor.current_path)
