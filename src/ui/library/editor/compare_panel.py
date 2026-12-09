"""The right half of the editor: every duplicate of the open poem on its own editable sheet."""

from collections.abc import Callable
from functools import partial
from pathlib import Path

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QMenu, QVBoxLayout, QWidget

from components.icon_button import IconButton, load_icon
from core.text.duplicates import CONTAINS, INSIDE, SHARES, Match
from helpers.files import show_in_file_manager
from ui.library.sheet.poem_sheet import PoemSheet
from ui.library.sheet.sheet_area import SheetArea

_SCRIPT_NAMES = {"Latin": "Латиница", "Cyrillic": "Кириллица"}
_RELATION_TEXTS = {CONTAINS: "содержит левый стих", INSIDE: "входит в левый файл"}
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
    delete_requested = pyqtSignal(object, bool)
    bulk_delete_requested = pyqtSignal(str)
    promote_requested = pyqtSignal(object)
    spelling_requested = pyqtSignal(object)

    def __init__(self, add_sheet, parent=None):
        super().__init__(parent)
        self._connect_sheet = add_sheet
        self._count_label = QLabel()
        bulk_button = IconButton(
            "fill/delete-bin-fill.svg", "Удалить копии в корзину сразу несколько; хотя бы одна всегда остаётся"
        )
        bulk_menu = QMenu(bulk_button)
        for kind, label in _BULK_ACTIONS:
            if kind is None:
                bulk_menu.addSeparator()
            elif kind == "primary":
                bulk_menu.addAction(
                    load_icon("fill/file-word-fill.svg"),
                    label,
                    partial(self.bulk_delete_requested.emit, kind),
                )
            elif kind == "copies":
                bulk_menu.addAction(
                    load_icon("fill/file-copy-fill.svg"),
                    label,
                    partial(self.bulk_delete_requested.emit, kind),
                )
            else:
                bulk_menu.addAction(
                    load_icon("fill/translate-2-fill.svg"),
                    label,
                    partial(self.bulk_delete_requested.emit, kind),
                )
        bulk_button.set_instant_menu(bulk_menu)
        close_button = IconButton("fill/close-fill.svg", "Закрыть сравнение (Esc)")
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
            sheet = PoemSheet()
            sheet.root = root
            if not sheet.load(path):
                continue
            promote_button = IconButton("fill/arrow-left-fill.svg", "Показать слева: поменять местами с левым файлом")
            folder_button = IconButton("fill/folder-open-fill.svg", "Показать в папке")
            delete_button = IconButton(
                "fill/delete-bin-fill.svg",
                "Удалить этот дубликат в корзину (правая кнопка: без подтверждения)",
                object_name="dangerButton",
            )
            delete_button.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            promote_button.clicked.connect(partial(self._request, self.promote_requested, sheet))
            folder_button.clicked.connect(partial(self._show_in_folder, sheet))
            sheet.header.error_badge.clicked.connect(partial(self._request, self.spelling_requested, sheet))
            delete_button.clicked.connect(partial(self._request_delete, sheet, True))
            delete_button.customContextMenuRequested.connect(partial(self._request_delete, sheet, False))
            sheet.header.add_actions(promote_button, folder_button, delete_button)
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

    def describe(self, matches: dict[Path, Match], language_of: Callable[[Path], str]) -> None:
        """Say on every sheet its file, script and how alike it is to the left poem."""
        for sheet in self.area.sheets:
            match = matches.get(sheet.path)
            if match is None:
                match_text = "уже отличается"
            elif match.relation == SHARES:
                match_text = f"общих фрагментов {min(99, int(match.similarity * 100))}%"
            elif match.relation:
                match_text = _RELATION_TEXTS[match.relation]
            elif match.similarity == 1.0:
                match_text = "совпадает"
            else:
                match_text = f"похоже на {min(99, int(match.similarity * 100))}%"
            is_exact = match is not None and not match.relation and match.similarity == 1.0
            sheet.header.describe(sheet.path, _SCRIPT_NAMES.get(language_of(sheet.path), ""), match_text, is_exact)

    def clear(self) -> None:
        """Remove every sheet."""
        for sheet in self.area.sheets:
            self.area.remove_sheet(sheet)

    def _request(self, signal, sheet: PoemSheet) -> None:
        signal.emit(sheet.path)

    def _request_delete(self, sheet: PoemSheet, confirm: bool, *_) -> None:
        self.delete_requested.emit(sheet.path, confirm)

    def _show_in_folder(self, sheet: PoemSheet) -> None:
        show_in_file_manager(sheet.path.parent)

    def _update_count(self) -> None:
        self._count_label.setText(f"Дубликаты: {len(self.area.sheets)}")
