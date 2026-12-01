"""The right half of the editor: every duplicate of the open poem on its own editable sheet."""
from collections.abc import Callable
from functools import partial
from pathlib import Path

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QMenu, QPushButton, QVBoxLayout, QWidget

from components.icon_button import IconButton
from ui.library.poem_sheet import PoemSheet
from ui.library.sheet_area import SheetArea

_SHEET_MINIMUM_HEIGHT = 420
_SCRIPT_NAMES = {"Latin": "Латиница", "Cyrillic": "Кириллица"}
_BULK_ACTIONS = (
    ("primary", "Только левый файл"),
    ("copies", "Все копии справа (оставить левый)"),
    (None, None),
    ("Cyrillic", "Всё на кириллице"),
    ("Latin", "Всё на латинице"),
)


class ComparePanel(QWidget):
    """Sheets of the duplicates, one under another, with deleting and swapping."""

    close_requested = pyqtSignal()
    delete_requested = pyqtSignal(object)
    bulk_delete_requested = pyqtSignal(str)
    promote_requested = pyqtSignal(object)

    def __init__(self, add_sheet, parent=None):
        super().__init__(parent)
        self._connect_sheet = add_sheet
        self._count_label = QLabel()
        bulk_button = QPushButton("Удалить копии")
        bulk_button.setToolTip("Удалить в корзину сразу несколько; хотя бы одна копия всегда остаётся")
        bulk_menu = QMenu(bulk_button)
        for kind, label in _BULK_ACTIONS:
            if kind is None:
                bulk_menu.addSeparator()
            else:
                bulk_menu.addAction(label, partial(self.bulk_delete_requested.emit, kind))
        bulk_button.setMenu(bulk_menu)
        close_button = IconButton("line/close-line.svg", "Закрыть сравнение (Esc)")
        self.area = SheetArea("compare_zoom")

        header_layout = QHBoxLayout()
        header_layout.addWidget(self._count_label, 1)
        header_layout.addWidget(bulk_button)
        header_layout.addWidget(close_button)
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.addLayout(header_layout)
        main_layout.addWidget(self.area, 1)
        self.hide()

        close_button.clicked.connect(self.close_requested)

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
            promote_button.setObjectName("ghostButton")
            delete_button = IconButton(
                "line/delete-bin-line.svg", "Удалить этот дубликат в корзину", object_name="dangerButton"
            )
            promote_button.clicked.connect(partial(self._request, self.promote_requested, sheet))
            delete_button.clicked.connect(partial(self._request, self.delete_requested, sheet))
            sheet.header.add_actions(promote_button, delete_button)
            sheet.header.show()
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

    def describe(self, matches: dict[Path, float], language_of: Callable[[Path], str]) -> None:
        """Say on every sheet its file, script and how alike it is to the left poem."""
        for sheet in self.area.sheets:
            similarity = matches.get(sheet.path, 0.0)
            if similarity == 1.0:
                match_text = "совпадает"
            elif similarity:
                match_text = f"похоже на {min(99, int(similarity * 100))}%"
            else:
                match_text = "уже отличается"
            sheet.header.describe(
                sheet.path, _SCRIPT_NAMES.get(language_of(sheet.path), ""), match_text, similarity == 1.0
            )

    def clear(self) -> None:
        """Remove every sheet."""
        for sheet in self.area.sheets:
            self.area.remove_sheet(sheet)

    def _request(self, signal, sheet: PoemSheet) -> None:
        signal.emit(sheet.path)

    def _update_count(self) -> None:
        self._count_label.setText(f"Дубликаты: {len(self.area.sheets)}")
