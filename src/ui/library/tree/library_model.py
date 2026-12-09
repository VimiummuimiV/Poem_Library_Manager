"""The tree model of the library: folders and poems in natural order, duplicates and the open file."""

import os
from pathlib import Path

from PyQt6.QtCore import QModelIndex, Qt, pyqtSignal
from PyQt6.QtGui import QStandardItem, QStandardItemModel

from components.icon_button import load_icon
from core.storage.collection_files import COLLECTION_PREFIX, COLLECTIONS_FOLDER
from core.storage.library_files import is_poem_file
from helpers.files import natural_key
from themes.theme import theme_manager

_PATH_ROLE = Qt.ItemDataRole.UserRole + 1
_FOLDER_ROLE = Qt.ItemDataRole.UserRole + 2
_COUNT_ROLE = Qt.ItemDataRole.UserRole + 3
_FOLDER_ICON = "fill/folder-fill.svg"
_POEM_ICON = "fill/file-word-fill.svg"
_COLLECTION_ICON = "fill/file-list-3-fill.svg"
_MAXIMUM_TOOLTIP_COPIES = 12


def _entries(folder: Path) -> list[tuple[Path, bool]]:
    """Folders first, then poems, each in natural order."""
    try:
        found = [(path, path.is_dir()) for path in folder.iterdir() if not path.name.startswith(".")]
    except OSError:
        return []
    shown = [(path, is_folder) for path, is_folder in found if is_folder or is_poem_file(path)]
    return sorted(shown, key=lambda entry: (not entry[1], natural_key(entry[0].name)))


def _is_collection_path(path: Path) -> bool:
    return path.parent.name == COLLECTIONS_FOLDER or path.name.startswith(COLLECTION_PREFIX)


def _icon_name(path: Path, is_folder: bool) -> str:
    if is_folder:
        return _FOLDER_ICON
    return _COLLECTION_ICON if _is_collection_path(path) else _POEM_ICON


class LibraryModel(QStandardItemModel):
    """Mirrors the library folder; renaming is only requested here and done by the tree."""

    rename_requested = pyqtSignal(object, str)
    poem_count_changed = pyqtSignal(int)
    marks_changed = pyqtSignal()  # only the drawing changes: a layoutChanged would lay the whole tree out again

    def __init__(self, parent=None):
        super().__init__(parent)
        self.root = Path()
        self.poem_count = 0  # every poem of the library; collections are not poems
        self.open_path: Path | None = None
        self._copies: dict[Path, list[Path]] = {}
        self._errors: dict[Path, int] = {}
        theme_manager.theme_changed.connect(self._reset_icons)

    def set_root(self, root: Path) -> None:
        """Show another folder."""
        self.root = root
        self.clear()
        self.refresh()

    def refresh(self) -> bool:
        """Bring the tree in line with the disk; returns True when something changed."""
        changed = self._sync(self.invisibleRootItem(), self.root)
        total = self._count_poems(self.invisibleRootItem())
        if total != self.poem_count:
            self.poem_count = total
            self.poem_count_changed.emit(total)
        return changed

    def path_of(self, index: QModelIndex) -> Path:
        """Return the file or folder of an index, the root for an invalid one."""
        return Path(index.data(_PATH_ROLE)) if index.isValid() else self.root

    def is_folder(self, index: QModelIndex) -> bool:
        """True for a folder (and for the root)."""
        return not index.isValid() or bool(index.data(_FOLDER_ROLE))

    def poem_count_of(self, index: QModelIndex) -> int:
        """Return how many poems lie in a folder and below it (0 for a file)."""
        return index.data(_COUNT_ROLE) or 0

    def index_of(self, path: Path) -> QModelIndex:
        """Return the index of a path, invalid when it is not in the tree."""
        if not path.is_relative_to(self.root):
            return QModelIndex()
        item = self.invisibleRootItem()
        current = self.root
        for part in path.relative_to(self.root).parts:
            current /= part
            wanted = os.path.normcase(current)  # Windows paths compare ignoring case
            item = next(
                (
                    item.child(row)
                    for row in range(item.rowCount())
                    if os.path.normcase(item.child(row).data(_PATH_ROLE)) == wanted
                ),
                None,
            )
            if item is None:
                return QModelIndex()
        return item.index() if item is not self.invisibleRootItem() else QModelIndex()

    def poem_paths(self, parent: QModelIndex = QModelIndex()) -> list[Path]:
        """Every poem file in the order of the tree, collections left out."""
        paths = []
        for row in range(self.rowCount(parent)):
            index = self.index(row, 0, parent)
            path = self.path_of(index)
            if self.is_folder(index):
                paths += self.poem_paths(index)
            elif not _is_collection_path(path):
                paths.append(path)
        return paths

    def folder_indexes(self, parent: QModelIndex = QModelIndex()):
        """Yield the index of every folder in the tree."""
        for row in range(self.rowCount(parent)):
            index = self.index(row, 0, parent)
            if self.is_folder(index):
                yield index
                yield from self.folder_indexes(index)

    def set_duplicates(self, copies: dict[Path, list[Path]]) -> None:
        """Remember the duplicates of every file that has them."""
        self._copies = copies
        self.marks_changed.emit()

    def copies_of(self, path: Path) -> list[Path]:
        """Return the other files with the same poem."""
        return self._copies.get(path, [])

    def set_errors(self, counts: dict[Path, int]) -> None:
        """Remember how many misspelled words every file has."""
        self._errors = {path: count for path, count in counts.items() if count}
        self.marks_changed.emit()

    def errors_of(self, path: Path) -> int:
        """Return the number of misspelled words of a file."""
        return self._errors.get(path, 0)

    def set_open_path(self, path: Path | None) -> None:
        """Mark the file shown in the editor."""
        self.open_path = path
        self.marks_changed.emit()

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        """List the duplicates in the tooltip."""
        if role == Qt.ItemDataRole.ToolTipRole and index.isValid() and not self.is_folder(index):
            copies = self.copies_of(self.path_of(index))
            if copies:
                listed = [f"{path.parent.name} / {path.stem}" for path in copies[:_MAXIMUM_TOOLTIP_COPIES]]
                if len(copies) > len(listed):
                    listed.append("…")
                return "\n".join([f"Дубликаты: {len(copies)}. Нажми на значок, чтобы сравнить", *listed])
            return None
        return super().data(index, role)

    def setData(self, index, value, role=Qt.ItemDataRole.EditRole):
        """Turn an edit of the name into a rename request."""
        if role != Qt.ItemDataRole.EditRole:
            return super().setData(index, value, role)
        name = value.strip()
        if name and name != index.data():
            self.rename_requested.emit(self.path_of(index), name)
        return False

    def _create_item(self, path: Path, is_folder: bool) -> QStandardItem:
        item = QStandardItem(load_icon(_icon_name(path, is_folder)), path.name if is_folder else path.stem)
        item.setData(str(path), _PATH_ROLE)
        item.setData(is_folder, _FOLDER_ROLE)
        flags = (
            Qt.ItemFlag.ItemIsEnabled
            | Qt.ItemFlag.ItemIsSelectable
            | Qt.ItemFlag.ItemIsEditable
            | Qt.ItemFlag.ItemIsDragEnabled
        )
        item.setFlags(flags | Qt.ItemFlag.ItemIsDropEnabled if is_folder else flags)
        return item

    def _sync(self, parent: QStandardItem, folder: Path) -> bool:
        entries = _entries(folder)
        wanted = {str(path) for path, _ in entries}
        changed = False
        for row in range(parent.rowCount() - 1, -1, -1):
            if parent.child(row).data(_PATH_ROLE) not in wanted:
                parent.removeRow(row)
                changed = True
        for row, (path, is_folder) in enumerate(entries):
            item = parent.child(row)
            if item is None or item.data(_PATH_ROLE) != str(path):
                item = self._create_item(path, is_folder)
                parent.insertRow(row, item)
                changed = True
            if is_folder:
                changed = self._sync(item, path) or changed
        return changed

    def _count_poems(self, parent: QStandardItem) -> int:
        """Store on every folder below parent the poems in it, and return the poems of parent."""
        total = 0
        for row in range(parent.rowCount()):
            item = parent.child(row)
            if item.data(_FOLDER_ROLE):
                count = self._count_poems(item)
                if item.data(_COUNT_ROLE) != count:
                    item.setData(count, _COUNT_ROLE)
                total += count
            elif not _is_collection_path(Path(item.data(_PATH_ROLE))):
                total += 1
        return total

    def _reset_icons(self) -> None:
        def reset(parent: QStandardItem) -> None:
            for row in range(parent.rowCount()):
                item = parent.child(row)
                item.setIcon(load_icon(_icon_name(Path(item.data(_PATH_ROLE)), item.data(_FOLDER_ROLE))))
                reset(item)

        reset(self.invisibleRootItem())
