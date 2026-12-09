"""Compose a collection: which poems, in what order, how it looks and where it is saved."""

from pathlib import Path

from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
)

from components.elided_label import ElidedLabel
from components.icon_button import IconButton
from core.storage.collection_files import CollectionOptions, free_collection_path, is_collection
from helpers.files import safe_filename
from ui.dialogs.poem_order_list import PoemOrderList

_SCRIPTS = (("", "Письмо: как в стихах"), ("Latin", "Всё в латиницу"), ("Cyrillic", "Всё в кириллицу"))
_CONTENTS_PLACES = (("", "Без содержания"), ("start", "Содержание в начале"), ("end", "Содержание в конце"))
_SIZE = (680, 640)


class CollectionDialog(QDialog):
    """With existing set, the dialog edits that collection and saves over it."""

    def __init__(
        self,
        root: Path,
        sources: list[Path],
        folder: Path,
        name: str,
        options: CollectionOptions,
        existing: Path | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self.setWindowTitle("Изменить сборник" if existing else "Новый сборник")
        self.resize(*_SIZE)
        self._root = root
        self._folder = folder
        self._existing = existing
        self._name_edit = QLineEdit(existing.stem if existing else name)
        self._name_edit.setReadOnly(existing is not None)
        self._order_list = PoemOrderList(root)
        self._order_list.add_paths(sources)
        add_button = IconButton("fill/file-add-fill.svg", "Добавить стихи из любых папок")
        self._order_list.buttons_layout.insertWidget(0, add_button)
        self._titles_box = QCheckBox("Показывать названия стихов")
        self._title_gap_box = QCheckBox("Пустая строка после названия")
        self._breaks_box = QCheckBox("Каждый стих с новой страницы")
        self._breaks_box.setToolTip(
            "Если выключено, следующий стих идёт через отступ в две строки; в начале листа отступа нет"
        )
        self._titles_box.setChecked(options.titles)
        self._title_gap_box.setChecked(options.blank_after_title)
        self._breaks_box.setChecked(options.page_breaks)
        self._contents_box = QComboBox()
        for key, label in _CONTENTS_PLACES:
            self._contents_box.addItem(label, key)
        place = "" if not options.contents else "end" if options.contents_at_end else "start"
        self._contents_box.setCurrentIndex(self._contents_box.findData(place))
        self._script_box = QComboBox()
        for key, label in _SCRIPTS:
            self._script_box.addItem(label, key)
        self._script_box.setCurrentIndex(self._script_box.findData(options.script))
        folder_button = IconButton("fill/folder-open-fill.svg", "Другая папка для сборника")
        folder_button.setEnabled(existing is None)
        self._path_label = ElidedLabel()
        self._count_label = QLabel()
        self._count_label.setObjectName("mutedLabel")
        buttons = QDialogButtonBox()
        self._build_button = QPushButton("Пересобрать" if existing else "Собрать")
        buttons.addButton(self._build_button, QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton("Отмена", QDialogButtonBox.ButtonRole.RejectRole)

        folder_layout = QHBoxLayout()
        folder_layout.addWidget(self._path_label, 1)
        folder_layout.addWidget(folder_button)
        main_layout = QVBoxLayout(self)
        main_layout.addWidget(QLabel("Название файла (номер _1, _2 добавится сам)"))
        main_layout.addWidget(self._name_edit)
        main_layout.addWidget(self._order_list, 1)
        main_layout.addWidget(self._count_label)
        for box in (self._titles_box, self._title_gap_box, self._breaks_box, self._contents_box, self._script_box):
            main_layout.addWidget(box)
        main_layout.addLayout(folder_layout)
        main_layout.addWidget(buttons)

        add_button.clicked.connect(self._add_files)
        folder_button.clicked.connect(self._choose_folder)
        self._name_edit.textChanged.connect(self._refresh)
        self._order_list.list.itemChanged.connect(self._refresh)
        self._order_list.list.model().rowsInserted.connect(self._refresh)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self._refresh()

    def target(self) -> Path:
        """The file the collection will be written to."""
        if self._existing is not None:
            return self._existing
        return free_collection_path(self._folder, safe_filename(self._name_edit.text(), "Сборник"))

    def name(self) -> str:
        """The heading inside the collection."""
        return self._name_edit.text().strip() or "Сборник"

    def sources(self) -> list[Path]:
        """The chosen poems in order."""
        return self._order_list.checked_paths()

    def options(self) -> CollectionOptions:
        """The chosen look."""
        place = self._contents_box.currentData()
        return CollectionOptions(
            titles=self._titles_box.isChecked(),
            contents=bool(place),
            contents_at_end=place == "end",
            page_breaks=self._breaks_box.isChecked(),
            blank_after_title=self._title_gap_box.isChecked(),
            script=self._script_box.currentData(),
        )

    def _add_files(self) -> None:
        filenames, _ = QFileDialog.getOpenFileNames(self, "Добавить стихи", str(self._root), "Стихи (*.docx *.txt)")
        paths = [Path(filename) for filename in filenames]
        self._order_list.add_paths([path for path in paths if not is_collection(path)])

    def _choose_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Папка для сборника", str(self._root))
        if folder:
            self._folder = Path(folder)
            self._refresh()

    def _refresh(self) -> None:
        count = len(self.sources())
        self._count_label.setText(f"Стихов в сборнике: {count}")
        self._path_label.set_full_text(str(self.target()))
        self._build_button.setEnabled(count > 0)
