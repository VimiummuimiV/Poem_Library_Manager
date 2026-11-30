"""The file model of the library: DOCX files and folders, duplicate numbers, moves by drag and drop."""
from pathlib import Path

from PyQt6.QtCore import QFileInfo, QModelIndex, Qt, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QFileSystemModel
from PyQt6.QtWidgets import QFileIconProvider

from components.icon_button import load_icon
from core.storage.library_files import POEM_SUFFIX, move_entry
from themes.theme import theme_manager

_DUPLICATE_TINT = QColor("#40d29922")
_COLUMN_NAMES = ("Имя", "№")
_NUMBER_COLUMN = 1


class _LibraryIconProvider(QFileIconProvider):
    def icon(self, source):
        """Return the themed folder or poem icon."""
        is_folder = source.isDir() if isinstance(source, QFileInfo) else source == QFileIconProvider.IconType.Folder
        return load_icon("line/folder-line.svg" if is_folder else "line/file-word-line.svg")


class LibraryModel(QFileSystemModel):
    """Shows poems without the extension, marks duplicates with a number and moves dropped entries."""

    entry_moved = pyqtSignal(object, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._duplicate_numbers: dict[Path, int] = {}
        self._icon_provider = _LibraryIconProvider()
        self.setReadOnly(False)
        self.setNameFilters([f"*{POEM_SUFFIX}"])
        self.setNameFilterDisables(False)
        self.setIconProvider(self._icon_provider)
        theme_manager.theme_changed.connect(self._reset_icons)

    def set_duplicate_numbers(self, numbers: dict[Path, int]) -> None:
        """Set the group number of every duplicated file."""
        self._duplicate_numbers = numbers

    def duplicate_number(self, index: QModelIndex) -> int:
        """Return the duplicate group number of the file at index, 0 for none."""
        return self._duplicate_numbers.get(Path(self.filePath(index)), 0)

    def columnCount(self, parent=QModelIndex()) -> int:
        """Name and duplicate number."""
        return len(_COLUMN_NAMES)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        """Return the column titles."""
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return _COLUMN_NAMES[section]
        return None

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        """Hide the extension, show the duplicate number and tint duplicated rows."""
        number = self.duplicate_number(index)
        if role == Qt.ItemDataRole.BackgroundRole and number:
            return QBrush(_DUPLICATE_TINT)
        if index.column() == _NUMBER_COLUMN:
            return self._number_data(number, role)
        value = super().data(index, role)
        is_name = role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.EditRole)
        if is_name and isinstance(value, str) and not self.isDir(index) and value.lower().endswith(POEM_SUFFIX):
            return value[: -len(POEM_SUFFIX)]
        return value

    def setData(self, index, value, role=Qt.ItemDataRole.EditRole):
        """Rename a file keeping its extension."""
        if role == Qt.ItemDataRole.EditRole and isinstance(value, str) and not self.isDir(index):
            value = value.strip()
            if value and not value.lower().endswith(POEM_SUFFIX):
                value += POEM_SUFFIX
        return super().setData(index, value, role)

    def supportedDropActions(self):
        """Dropped entries are moved."""
        return Qt.DropAction.MoveAction

    def dropMimeData(self, data, action, row, column, parent):
        """Move the dropped files and folders into the folder dropped on."""
        target = Path(self.filePath(parent)) if parent.isValid() else Path(self.rootPath())
        target_folder = target if target.is_dir() else target.parent
        moved = False
        for url in data.urls():
            source = Path(url.toLocalFile())
            try:
                destination = move_entry(source, target_folder)
            except (OSError, ValueError):
                continue
            moved = True
            if destination != source:
                self.entry_moved.emit(source, destination)
        return moved

    def _number_data(self, number: int, role):
        if role == Qt.ItemDataRole.DisplayRole:
            return str(number) if number else ""
        if role == Qt.ItemDataRole.TextAlignmentRole:
            return Qt.AlignmentFlag.AlignCenter
        if role == Qt.ItemDataRole.ForegroundRole and number:
            return QBrush(QColor(theme_manager.tokens["accent"]))
        if role == Qt.ItemDataRole.ToolTipRole and number:
            return f"Дубликат №{number}. Нажми, чтобы перейти к другому экземпляру"
        return None

    def _reset_icons(self) -> None:
        self._icon_provider = _LibraryIconProvider()
        self.setIconProvider(self._icon_provider)
