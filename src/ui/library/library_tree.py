"""The file manager tree of the library: browse, open, create, rename, move and delete."""
from functools import partial
from pathlib import Path

from PyQt6.QtCore import QFile, Qt, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import QAbstractItemView, QHeaderView, QInputDialog, QMenu, QMessageBox, QTreeView

from core.storage.library_files import create_folder, create_poem, list_folders, move_entry
from helpers.lifetime import run_after_delay
from ui.library.library_model import LibraryModel

_NUMBER_COLUMN_WIDTH = 44
_SELECT_RETRY_DELAY_MS = 100
_SELECT_RETRY_COUNT = 20
_ROOT_FOLDER_LABEL = "(корневая папка)"


class LibraryTree(QTreeView):
    """Tree of the library folders and poems; a click on a poem opens it."""

    file_selected = pyqtSignal(object)
    entry_moved = pyqtSignal(object, object)
    entry_renamed = pyqtSignal(object, object)
    entry_deleted = pyqtSignal(object)
    duplicate_jump_requested = pyqtSignal(object)
    status_message = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._root = Path()
        self._user_navigation = False
        self._model = LibraryModel(self)
        self.setModel(self._model)
        self.setHeaderHidden(True)
        self.setUniformRowHeights(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setEditTriggers(QAbstractItemView.EditTrigger.EditKeyPressed)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setDropIndicatorShown(True)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        header = self.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        header.resizeSection(1, _NUMBER_COLUMN_WIDTH)

        self._model.entry_moved.connect(self.entry_moved)
        self._model.fileRenamed.connect(self._on_file_renamed)
        self.selectionModel().currentChanged.connect(self._on_current_changed)
        self.clicked.connect(self._on_clicked)
        self.customContextMenuRequested.connect(self._show_context_menu)

    def set_root(self, root: Path) -> None:
        """Show the contents of root."""
        self._root = root
        self.setRootIndex(self._model.setRootPath(str(root)))

    def set_duplicate_numbers(self, numbers: dict[Path, int]) -> None:
        """Show the duplicate group number next to every duplicated file."""
        self._model.set_duplicate_numbers(numbers)
        self.viewport().update()

    def select_path(self, path: Path | None, *, edit: bool = False, silent: bool = False) -> None:
        """Select (and reveal) a file or folder, waiting for the model to see it; silent skips opening it."""
        if path is not None:
            self._select_when_ready(path, edit, silent, _SELECT_RETRY_COUNT)

    def create_folder(self, parent: Path) -> None:
        """Create a folder in parent and let the user name it."""
        try:
            folder = create_folder(parent)
        except OSError as error:
            QMessageBox.critical(self, "Не удалось создать папку", str(error))
            return
        self.select_path(folder, edit=True, silent=True)

    def create_poem(self, parent: Path) -> None:
        """Create an empty poem in parent and open it."""
        try:
            path = create_poem(parent)
        except OSError as error:
            QMessageBox.critical(self, "Не удалось создать стихотворение", str(error))
            return
        self.select_path(path)

    def create_folder_here(self) -> None:
        """Create a folder in the selected folder (or next to the selected poem)."""
        self.create_folder(self._target_folder(self.currentIndex()))

    def create_poem_here(self) -> None:
        """Create a poem in the selected folder (or next to the selected poem)."""
        self.create_poem(self._target_folder(self.currentIndex()))

    def mousePressEvent(self, event):
        """A click selects, and a selected poem is opened."""
        self._user_navigation = True
        super().mousePressEvent(event)
        self._user_navigation = False

    def keyPressEvent(self, event):
        """Arrow keys open poems; Delete moves the selection to the trash."""
        if event.key() == Qt.Key.Key_Delete:
            self.delete_selected()
            return
        self._user_navigation = True
        super().keyPressEvent(event)
        self._user_navigation = False

    def delete_selected(self) -> None:
        """Move the selected files and folders to the trash after a confirmation."""
        paths = self._selected_paths()
        if not paths:
            return
        names = ", ".join(path.name for path in paths[:3]) + ("…" if len(paths) > 3 else "")
        answer = QMessageBox.question(
            self, "Удалить", f"Переместить в корзину: {names}?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        for path in paths:
            if QFile.moveToTrash(str(path)):
                self.entry_deleted.emit(path)
            else:
                QMessageBox.critical(self, "Не удалось удалить", str(path))

    def move_selected(self) -> None:
        """Ask for a folder and move the selection into it."""
        paths = self._selected_paths()
        if not paths:
            return
        labels = {
            _ROOT_FOLDER_LABEL if folder == self._root else str(folder.relative_to(self._root)): folder
            for folder in list_folders(self._root)
            if not any(folder == path or path in folder.parents for path in paths)
        }
        label, accepted = QInputDialog.getItem(self, "Переместить в…", "Папка:", list(labels), 0, False)
        if not accepted:
            return
        for path in paths:
            try:
                destination = move_entry(path, labels[label])
            except (OSError, ValueError) as error:
                QMessageBox.critical(self, "Не удалось переместить", str(error))
                return
            if destination != path:
                self.entry_moved.emit(path, destination)

    def _select_when_ready(self, path: Path, edit: bool, silent: bool, attempts: int) -> None:
        index = self._model.index(str(path))
        if not index.isValid():
            if attempts:
                run_after_delay(self, _SELECT_RETRY_DELAY_MS, partial(self._select_when_ready, path, edit, silent, attempts - 1))
            return
        self._user_navigation = not silent
        self.setCurrentIndex(index)
        self._user_navigation = False
        self.scrollTo(index)
        if edit:
            self.edit(index)

    def _selected_paths(self) -> list[Path]:
        paths = {Path(self._model.filePath(index)) for index in self.selectionModel().selectedRows(0)}
        return sorted(path for path in paths if not any(parent in paths for parent in path.parents))

    def _target_folder(self, index) -> Path:
        if not index.isValid():
            return self._root
        path = Path(self._model.filePath(index))
        return path if self._model.isDir(index) else path.parent

    def _on_current_changed(self, current, previous) -> None:
        if self._user_navigation and current.isValid() and not self._model.isDir(current):
            self.file_selected.emit(Path(self._model.filePath(current)))

    def _on_clicked(self, index) -> None:
        if index.column() == 1 and self._model.duplicate_number(index):
            self.duplicate_jump_requested.emit(Path(self._model.filePath(index)))

    def _on_file_renamed(self, directory: str, old_name: str, new_name: str) -> None:
        self.entry_renamed.emit(Path(directory) / old_name, Path(directory) / new_name)

    def _show_context_menu(self, position) -> None:
        index = self.indexAt(position)
        if index.isValid() and index not in self.selectionModel().selectedIndexes():
            self.setCurrentIndex(index)
        folder = self._target_folder(index)
        menu = QMenu(self)
        menu.addAction("Новая папка", partial(self.create_folder, folder))
        menu.addAction("Новое стихотворение", partial(self.create_poem, folder))
        if index.isValid():
            menu.addSeparator()
            if self._model.duplicate_number(index):
                path = Path(self._model.filePath(index))
                menu.addAction("Перейти к дубликату", partial(self.duplicate_jump_requested.emit, path))
            menu.addAction("Переименовать (F2)", partial(self.edit, index.siblingAtColumn(0)))
            menu.addAction("Переместить в…", self.move_selected)
            menu.addAction("Показать в папке", partial(self._show_in_file_manager, folder if self._model.isDir(index) else Path(self._model.filePath(index)).parent))
            menu.addSeparator()
            menu.addAction("Удалить", self.delete_selected)
        menu.exec(self.viewport().mapToGlobal(position))

    def _show_in_file_manager(self, folder: Path) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))
