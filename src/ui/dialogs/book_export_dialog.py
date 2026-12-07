"""Export a collection to other formats: which formats, where, and how the pages look."""
from pathlib import Path

from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout, QLineEdit, QVBoxLayout, QWidget,
)

from components.icon_button import IconButton
from core.state import collection_sources
from core.state.ui_state import ui_state
from core.storage.book_export.export_options import (
    FORMATS, PAGE_SIZES_MM, PLACEMENT_CONTINUOUS, PLACEMENT_NEW_PAGE, PLACEMENTS, ExportOptions,
)
from core.storage.collection_files import CollectionOptions
from core.storage.docx_files import MARGIN_SETTINGS
from settings.config import config

_STATE_KEY = "book_export"
_EXPORT_FOLDER = "Экспорт"
_FIELD_WIDTH = 300
_PAGED_HINT = "Только для форматов с листами: PDF, IDML, HTML"
_DEFAULT_FORMATS = ["pdf", "epub"]
_CONTENTS_NONE, _CONTENTS_START, _CONTENTS_END = "none", "start", "end"
_CONTENTS_CHOICES = ((_CONTENTS_NONE, "Нет"), (_CONTENTS_START, "В начале"), (_CONTENTS_END, "В конце"))


class BookExportDialog(QDialog):
    """Starts from the look of the collection; the formats, the author and the page are remembered."""

    def __init__(self, collection: Path, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Экспорт сборника")
        recipe = collection_sources.recall(collection)
        look = recipe[1] if recipe else CollectionOptions()
        saved = ui_state.get(_STATE_KEY) or {}
        self._format_boxes = {export_format.key: QCheckBox(export_format.label) for export_format in FORMATS}
        for key, box in self._format_boxes.items():
            box.setChecked(key in saved.get("formats", _DEFAULT_FORMATS))
            box.toggled.connect(self._update_state)
        self._folder_edit = QLineEdit(str(collection.parent / _EXPORT_FOLDER))
        self._folder_edit.setMinimumWidth(_FIELD_WIDTH)
        folder_button = IconButton("line/folder-open-line.svg", "Выбрать папку")
        self._author_edit = QLineEdit(saved.get("author", ""))
        self._author_edit.setPlaceholderText("Для PDF, EPUB, FB2 и IDML")
        self._size_box = QComboBox()
        self._size_box.addItems(PAGE_SIZES_MM)
        self._size_box.setCurrentText(saved.get("page_size", "A4"))
        self._placement_box = QComboBox()
        for key, label in PLACEMENTS:
            self._placement_box.addItem(label, key)
        placement = PLACEMENT_NEW_PAGE if look.page_breaks else PLACEMENT_CONTINUOUS
        self._placement_box.setCurrentIndex(self._placement_box.findData(placement))
        self._numbers_box = QCheckBox("Номера страниц")
        self._numbers_box.setChecked(saved.get("page_numbers", True))
        self._titles_box = QCheckBox("Названия стихов")
        self._titles_box.setChecked(look.titles)
        self._contents_box = QComboBox()
        for key, label in _CONTENTS_CHOICES:
            self._contents_box.addItem(label, key)
        self._contents_box.setCurrentIndex(self._contents_box.findData(
            _CONTENTS_NONE if not look.contents else _CONTENTS_END if look.contents_at_end else _CONTENTS_START,
        ))
        self._gap_box = QCheckBox("Пустая строка после названия")
        self._gap_box.setChecked(look.blank_after_title)
        for widget in (self._size_box, self._placement_box, self._numbers_box):
            widget.setToolTip(_PAGED_HINT)
        self._buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self._buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Экспортировать")

        formats_layout = QVBoxLayout()
        for box in self._format_boxes.values():
            formats_layout.addWidget(box)
        folder_layout = QHBoxLayout()
        folder_layout.addWidget(self._folder_edit, 1)
        folder_layout.addWidget(folder_button)
        form_layout = QFormLayout()
        form_layout.addRow("Форматы", self._wrap(formats_layout))
        form_layout.addRow("Папка", self._wrap(folder_layout))
        form_layout.addRow("Автор", self._author_edit)
        form_layout.addRow("Страница", self._size_box)
        form_layout.addRow("Стихи", self._placement_box)
        form_layout.addRow("", self._numbers_box)
        form_layout.addRow("", self._titles_box)
        form_layout.addRow("", self._gap_box)
        form_layout.addRow("Содержание", self._contents_box)
        main_layout = QVBoxLayout(self)
        main_layout.addLayout(form_layout)
        main_layout.addWidget(self._buttons)

        folder_button.clicked.connect(self._choose_folder)
        self._buttons.accepted.connect(self._accept)
        self._buttons.rejected.connect(self.reject)
        self._update_state()
        self.setFixedSize(self.sizeHint())

    @staticmethod
    def _wrap(layout) -> QWidget:
        widget = QWidget()
        layout.setContentsMargins(0, 0, 0, 0)
        widget.setLayout(layout)
        return widget

    def keys(self) -> list[str]:
        """The chosen formats in the order of the list."""
        return [key for key, box in self._format_boxes.items() if box.isChecked()]

    def folder(self) -> Path:
        """The folder for the files."""
        return Path(self._folder_edit.text().strip())

    def options(self) -> ExportOptions:
        """The look of the book; the margins are the ones of the page settings."""
        margins = tuple(config.get(MARGIN_SETTINGS[side]) for side in ("top", "bottom", "left", "right"))
        return ExportOptions(
            margins_cm=margins, author=self._author_edit.text().strip(), page_size=self._size_box.currentText(),
            page_numbers=self._numbers_box.isChecked(), placement=self._placement_box.currentData(),
            titles=self._titles_box.isChecked(), contents=self._contents_box.currentData() != _CONTENTS_NONE,
            contents_at_end=self._contents_box.currentData() == _CONTENTS_END, blank_after_title=self._gap_box.isChecked(),
        )

    def _update_state(self) -> None:
        paged = any(export_format.paged and self._format_boxes[export_format.key].isChecked() for export_format in FORMATS)
        for widget in (self._size_box, self._placement_box, self._numbers_box):
            widget.setEnabled(paged)
        self._buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(bool(self.keys()))

    def _choose_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Папка для экспорта", self._folder_edit.text())
        if folder:
            self._folder_edit.setText(folder)

    def _accept(self) -> None:
        if not self._folder_edit.text().strip():
            return
        ui_state.set(_STATE_KEY, {
            "formats": self.keys(), "author": self._author_edit.text().strip(),
            "page_size": self._size_box.currentText(), "page_numbers": self._numbers_box.isChecked(),
        })
        self.accept()
