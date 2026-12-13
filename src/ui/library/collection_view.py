"""Reading a collection: the list of its poems on the left, one poem sheet on the right."""

from pathlib import Path

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QCheckBox, QHBoxLayout, QListWidget, QSplitter, QVBoxLayout, QWidget

from components.elided_label import ElidedLabel
from components.auto_repeat import repeat_while_held
from components.hotkeys import CONTROL, add_hotkey
from components.icon_button import IconButton
from components.toast import copy_text_with_toast, open_with_toast
from components.tree_toggle_button import TreeToggleButton
from components.zoom_shortcuts import add_zoom_shortcuts
from core.models import PoemDocument
from core.state import collection_sources
from core.state.ui_state import ui_state
from core.storage.collection_files import read_collection
from ui.dialogs.print_dialog import print_files
from ui.library.sheet.poem_sheet import PoemSheet
from ui.library.sheet.sheet_area import SheetArea

_LIST_WIDTH = 240


class CollectionView(QWidget):
    """Read-only: a collection is changed by editing its poems and rebuilding it."""

    close_requested = pyqtSignal()
    edit_requested = pyqtSignal(object)
    rebuild_requested = pyqtSignal(object)
    export_requested = pyqtSignal(object)
    source_requested = pyqtSignal(object)
    tree_toggle_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.path: Path | None = None
        self._poems: list[PoemDocument] = []
        self._sources: list[Path] = []
        self._name_label = ElidedLabel()
        self._tree_button = TreeToggleButton()
        previous_button = IconButton("fill/arrow-up-s-fill.svg", "Предыдущий стих (Page Up)")
        next_button = IconButton("fill/arrow-down-s-fill.svg", "Следующий стих (Page Down)")
        self._titles_box = QCheckBox("Названия")
        self._titles_box.setChecked(ui_state.get("collection_titles", True))
        self._source_button = IconButton("fill/file-edit-fill.svg", "Править этот стих в редакторе")
        self._edit_button = IconButton("fill/file-list-3-fill.svg", "Изменить состав сборника…")
        self._rebuild_button = IconButton(
            "line/refresh-line.svg", "Пересобрать из тех же файлов, с их нынешним текстом"
        )
        copy_button = IconButton("line/clipboard-line.svg", "Скопировать весь стих с названием")
        print_button = IconButton("line/printer-line.svg", "Печать всего сборника (Ctrl+P)")
        export_button = IconButton("line/download-line.svg", "Экспортировать сборник: PDF, IDML, EPUB, FB2, HTML, TXT…")
        word_button = IconButton("fill/external-link-fill.svg", "Открыть в программе по умолчанию")
        close_button = IconButton("fill/close-fill.svg", "Вернуться к редактору")
        self._list = QListWidget()
        self._area = SheetArea("collection_zoom")
        self._sheet = PoemSheet()
        self._area.add_sheet(self._sheet)

        header_layout = QHBoxLayout()
        header_layout.addWidget(self._tree_button)
        header_layout.addWidget(self._name_label, 1)
        for widget in (
            previous_button,
            next_button,
            self._titles_box,
            copy_button,
            self._source_button,
            self._edit_button,
            self._rebuild_button,
            print_button,
            export_button,
            word_button,
            close_button,
        ):
            header_layout.addWidget(widget)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(self._list)
        splitter.addWidget(self._area)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([_LIST_WIDTH, _LIST_WIDTH * 3])
        main_layout = QVBoxLayout(self)
        main_layout.addLayout(header_layout)
        main_layout.addWidget(splitter, 1)

        self._tree_button.clicked.connect(self.tree_toggle_requested)
        self._list.currentRowChanged.connect(self._show_poem)
        self._titles_box.toggled.connect(self._on_titles_toggled)
        previous_button.setShortcut(Qt.Key.Key_PageUp)
        next_button.setShortcut(Qt.Key.Key_PageDown)
        previous_button.clicked.connect(lambda: self._step(-1))
        next_button.clicked.connect(lambda: self._step(1))
        copy_button.clicked.connect(self._copy_poem)
        print_button.clicked.connect(self._print_collection)
        add_hotkey(self, CONTROL, Qt.Key.Key_P, self._print_collection, window_wide=True)
        self._source_button.clicked.connect(self._open_source)
        self._edit_button.clicked.connect(lambda: self.edit_requested.emit(self.path))
        self._rebuild_button.clicked.connect(lambda: self.rebuild_requested.emit(self.path))
        export_button.clicked.connect(lambda: self.export_requested.emit(self.path))
        word_button.clicked.connect(lambda: open_with_toast(self, self.path))
        close_button.clicked.connect(self.close_requested)
        repeat_while_held(previous_button, next_button)
        add_zoom_shortcuts(
            self, self._area.step_zoom, self._area.reset_zoom, self._area.fit_width, self._area.toggle_flow
        )

    def show_tree_state(self, tree_shown: bool) -> None:
        """Follow the file tree: the button shows what its next click does."""
        self._tree_button.show_state(tree_shown)

    def load(self, path: Path) -> str:
        """Show a collection; returns an error text, empty on success."""
        try:
            poems = read_collection(path)
        except Exception as error:
            return str(error)
        row = self._list.currentRow() if path == self.path else 0
        self.path = path
        self._poems = poems
        recipe = collection_sources.recall(path)
        self._sources = recipe[0] if recipe else []
        self._edit_button.setEnabled(recipe is not None)
        self._rebuild_button.setEnabled(recipe is not None)
        self._name_label.set_full_text(f"{path.stem} · стихов: {len(poems)}")
        self._list.clear()
        self._list.addItems([f"{number}. {poem.title}" for number, poem in enumerate(poems, 1)])
        self._list.setCurrentRow(max(0, min(row, len(poems) - 1)))
        return ""

    def refresh_page_setup(self) -> None:
        """Show the page size and margins of the settings on the sheet."""
        self._sheet.apply_page_setup()

    def _current_source(self) -> Path | None:
        """The file of the shown poem, known while the collection still has the order it was built in."""
        row = self._list.currentRow()
        if len(self._sources) != len(self._poems) or not 0 <= row < len(self._sources):
            return None
        return self._sources[row] if self._sources[row].is_file() else None

    def _show_poem(self, row: int) -> None:
        if 0 <= row < len(self._poems):
            self._sheet.show_poem(self._poems[row], self._titles_box.isChecked())
            self._area.show_sheet(self._sheet)
        else:
            self._sheet.clear()
        self._source_button.setEnabled(self._current_source() is not None)

    def _copy_poem(self) -> None:
        copy_text_with_toast(self, self._sheet.current_poem().plain_text, "Стих скопирован")

    def _print_collection(self) -> None:
        """Print the file of the collection as it is laid out, contents included."""
        print_files(self, [self.path])

    def _step(self, step: int) -> None:
        row = self._list.currentRow() + step
        if 0 <= row < self._list.count():
            self._list.setCurrentRow(row)

    def _on_titles_toggled(self, checked: bool) -> None:
        ui_state.set("collection_titles", checked)
        self._show_poem(self._list.currentRow())

    def _open_source(self) -> None:
        source = self._current_source()
        if source is not None:
            self.source_requested.emit(source)
