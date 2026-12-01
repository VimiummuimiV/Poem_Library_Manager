"""The right half of the editor: every duplicate of the open poem on its own editable sheet."""
from functools import partial
from pathlib import Path

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from components.icon_button import IconButton
from ui.library.poem_sheet import PoemSheet
from ui.library.sheet_area import SheetArea

_SHEET_MINIMUM_HEIGHT = 420
_SAME_NOTE = "совпадает"
_DIFFERENT_NOTE = "уже отличается"


class ComparePanel(QWidget):
    """Sheets of the duplicates, one under another, with deleting and swapping."""

    close_requested = pyqtSignal()
    delete_requested = pyqtSignal(object)
    delete_primary_requested = pyqtSignal()
    promote_requested = pyqtSignal(object)

    def __init__(self, add_sheet, parent=None):
        super().__init__(parent)
        self._connect_sheet = add_sheet
        self._count_label = QLabel()
        delete_primary_button = QPushButton("Удалить левый файл")
        delete_primary_button.setToolTip("Левый файл уйдёт в корзину, первый дубликат займёт его место")
        close_button = IconButton("line/close-line.svg", "Закрыть сравнение (Esc)")
        self.area = SheetArea("compare_zoom")

        header_layout = QHBoxLayout()
        header_layout.addWidget(self._count_label, 1)
        header_layout.addWidget(delete_primary_button)
        header_layout.addWidget(close_button)
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.addLayout(header_layout)
        main_layout.addWidget(self.area, 1)
        self.hide()

        close_button.clicked.connect(self.close_requested)
        delete_primary_button.clicked.connect(self.delete_primary_requested)

    def paths(self) -> list[Path]:
        """The files shown, top to bottom."""
        return [sheet.path for sheet in self.area.sheets]

    def show_files(self, paths: list[Path], root: Path) -> None:
        """Show these files; the previous sheets must be committed first."""
        self.clear()
        for path in paths:
            sheet = PoemSheet(_SHEET_MINIMUM_HEIGHT)
            sheet.root = root
            if not sheet.load(path):
                continue
            promote_button = QPushButton("Показать слева")
            delete_button = IconButton(
                "line/delete-bin-line.svg", "Удалить этот дубликат в корзину", object_name="sheetButton"
            )
            promote_button.clicked.connect(partial(self._request, self.promote_requested, sheet))
            delete_button.clicked.connect(partial(self._request, self.delete_requested, sheet))
            sheet.header_layout.addWidget(promote_button)
            sheet.header_layout.addWidget(delete_button)
            sheet.show_name(_SAME_NOTE)
            self._connect_sheet(sheet)
            self.area.add_sheet(sheet)
            sheet.fit_height()
        self._update_count()
        self.show()

    def remove_file(self, path: Path) -> None:
        """Take the sheet of a file off the panel."""
        for sheet in self.area.sheets:
            if sheet.is_inside(path):
                self.area.remove_sheet(sheet)
        self._update_count()

    def mark_matches(self, is_same) -> None:
        """Say on every sheet whether it still matches the left poem."""
        for sheet in self.area.sheets:
            sheet.show_name(_SAME_NOTE if is_same(sheet.path) else _DIFFERENT_NOTE)

    def clear(self) -> None:
        """Remove every sheet."""
        for sheet in self.area.sheets:
            self.area.remove_sheet(sheet)

    def _request(self, signal, sheet: PoemSheet) -> None:
        signal.emit(sheet.path)

    def _update_count(self) -> None:
        self._count_label.setText(f"Дубликаты: {len(self.area.sheets)}")
