"""The file manager tree of the library: browse, open, create, rename, move, delete and batch actions."""

from functools import partial
from pathlib import Path

from PyQt6.QtCore import QItemSelection, QItemSelectionModel, Qt, pyqtSignal
from PyQt6.QtGui import QKeySequence
from PyQt6.QtWidgets import QAbstractItemView, QApplication, QInputDialog, QMenu, QMessageBox, QTreeView

from components.auto_scroll import AutoScroller
from components.hotkeys import NO_MODIFIER, add_hotkey
from components.icon_button import load_icon
from components.menu_actions import add_shortcut_action
from core.storage.collection_files import is_collection
from core.storage.library_files import create_folder, create_poem, list_folders, list_poems, move_entry, rename_entry
from core.storage.library_index import moved_path
from core.storage.numbering import next_number, numbered_stem, split_number, stem_keeping_number, taken_numbers
from core.storage.poem_files import POEM_SUFFIX
from core.text.rich_edit import apply_to_text
from core.text.spelling import spell_checker
from helpers.files import move_to_trash, show_in_file_manager
from settings.config import config
from ui.library.tree.library_delegate import LibraryDelegate
from ui.library.tree.library_model import LibraryModel
from ui.dialogs.question import ask

_ROOT_FOLDER_LABEL = "(корневая папка)"


class LibraryTree(QTreeView):
    """Tree of the library folders and poems; a click on a poem opens it."""

    file_selected = pyqtSignal(object)
    entry_moved = pyqtSignal(object, object)
    spelling_requested = pyqtSignal(object)
    entry_deleted = pyqtSignal(object)
    deletion_finished = pyqtSignal(object)
    compare_requested = pyqtSignal(object)
    compare_toggled = pyqtSignal(object)
    batch_requested = pyqtSignal(object)
    number_requested = pyqtSignal(object, str)
    number_taken = pyqtSignal(object, int, bool)
    order_requested = pyqtSignal(object)
    collection_requested = pyqtSignal(object)
    collection_export_requested = pyqtSignal(object)
    print_requested = pyqtSignal(object)
    external_open_requested = pyqtSignal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._user_navigation = False  # the keyboard is moving the current row, so poems open on the way
        self._clicked_path: Path | None = None  # pressed with the left button alone; opens on release
        self._badge_pressed = False
        self.library = LibraryModel(self)
        self._delegate = LibraryDelegate(self)
        self.setModel(self.library)
        self.library.marks_changed.connect(self.viewport().update)
        self.setItemDelegate(self._delegate)
        self.setHeaderHidden(True)
        self.setUniformRowHeights(True)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self._auto_scroller = AutoScroller(self)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setEditTriggers(QAbstractItemView.EditTrigger.EditKeyPressed)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setDropIndicatorShown(True)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        add_hotkey(self, NO_MODIFIER, Qt.Key.Key_F3, self.move_selected)

        # queued: the rename must not rebuild the model while the name editor is still closing
        self.library.rename_requested.connect(self._rename, Qt.ConnectionType.QueuedConnection)
        self.selectionModel().currentChanged.connect(self._on_current_changed)
        self.customContextMenuRequested.connect(self._show_context_menu)

    def set_root(self, root: Path) -> None:
        """Show the contents of root."""
        self.library.set_root(root)

    def has_expanded_folder(self) -> bool:
        """True when at least one folder is open."""
        return any(self.isExpanded(index) for index in self.library.folder_indexes())

    def expanded_folders(self) -> list[Path]:
        """The folders that are open."""
        return [self.library.path_of(index) for index in self.library.folder_indexes() if self.isExpanded(index)]

    def shown_path(self) -> Path:
        """The path of the current row; the library folder when there is none or it is hidden in a closed folder."""
        index = self.currentIndex()
        parent = index.parent()
        while parent.isValid():
            if not self.isExpanded(parent):
                return self.library.root
            parent = parent.parent()
        return self.library.path_of(index)

    def expand_folders(self, folders: list[Path]) -> None:
        """Open folders; those that are not in the tree any more are skipped."""
        for folder in folders:
            index = self.library.index_of(folder)
            if index.isValid():
                self.expand(index)

    def refresh(self, moved: list[tuple[Path, Path]] = ()) -> bool:
        """Read the disk again, keeping moved folders expanded; returns True when something changed."""
        expanded = self.expanded_folders()
        changed = self.library.refresh()
        self.expand_folders([moved_path(path, moved) for path in expanded])
        return changed

    def select_path(self, path: Path | None, *, edit: bool = False, silent: bool = False) -> None:
        """Select a file or folder and scroll it to the middle; silent skips opening it."""
        if path is None:
            return
        index = self.library.index_of(path)
        if not index.isValid():
            return
        self._expand_parents(index)
        self._user_navigation = not silent
        self.setCurrentIndex(index)
        self._user_navigation = False
        self.scrollTo(index, QAbstractItemView.ScrollHint.PositionAtCenter)
        if edit:
            self.edit(index)

    def show_open(self, path: Path | None) -> None:
        """Select the row of an opened file; a row that is current already keeps the selection and the scroll."""
        if path != self.library.path_of(self.currentIndex()):
            self.select_path(path, silent=True)

    def select_files(self, paths: list[Path], *, focus: bool = True) -> None:
        """Select several files at once, expanding their folders."""
        selection = QItemSelection()
        first = None
        for path in paths:
            index = self.library.index_of(path)
            if index.isValid():
                self._expand_parents(index)
                selection.select(index, index)
                first = first or index
        self.selectionModel().select(selection, QItemSelectionModel.SelectionFlag.ClearAndSelect)
        if first is not None:
            self.selectionModel().setCurrentIndex(first, QItemSelectionModel.SelectionFlag.NoUpdate)
            self.scrollTo(first)
        if focus:
            self.setFocus()

    def selected_paths(self) -> list[Path]:
        """The selected files and folders, without those inside a selected folder."""
        paths = {self.library.path_of(index) for index in self.selectionModel().selectedRows()}
        return sorted(path for path in paths if not any(parent in paths for parent in path.parents))

    def create_folder(self, parent: Path) -> None:
        """Create a folder in parent and let the user name it."""
        try:
            folder = create_folder(parent)
        except OSError as error:
            QMessageBox.critical(self, "Не удалось создать папку", str(error))
            return
        self.refresh()
        self.select_path(folder, edit=True, silent=True)

    def make_poem(self, parent: Path) -> Path | None:
        """Create an empty poem in parent (numbered like its neighbors); None when it cannot be created."""
        try:
            path = create_poem(parent)
            if taken_numbers(parent):
                path = rename_entry(path, numbered_stem(next_number(parent), path.stem))
        except OSError as error:
            QMessageBox.critical(self, "Не удалось создать стихотворение", str(error))
            return None
        self.refresh()
        return path

    def create_poem(self, parent: Path) -> None:
        """Create an empty poem in parent, open it and let the user name it."""
        path = self.make_poem(parent)
        if path is not None:
            self.select_path(path)
            self.edit(self.library.index_of(path))

    def current_folder(self) -> Path:
        """The selected folder, the folder of the selected poem, or the library root when nothing is selected."""
        return self._target_folder(self.currentIndex())

    def create_folder_here(self) -> None:
        """Create a folder in the selected folder (or next to the selected poem)."""
        self.create_folder(self.current_folder())

    def create_poem_here(self) -> None:
        """Create a poem in the selected folder (or next to the selected poem)."""
        self.create_poem(self.current_folder())

    def mousePressEvent(self, event):
        """The badges act at once; a poem opens on release, so a press can start a drag of the whole selection."""
        position = event.position().toPoint()
        index = self.indexAt(position)
        is_left = event.button() == Qt.MouseButton.LeftButton
        self._clicked_path = None
        self._badge_pressed = False
        if is_left and index.isValid():
            path = self.library.path_of(index)
            copies = self.library.copies_of(path)
            row = self.visualRect(index)
            signal = None
            if copies and self._delegate.badge_rect(row).contains(position):
                signal = self.compare_toggled
            elif self.library.errors_of(path) and self._delegate.error_badge_rect(row, bool(copies)).contains(position):
                signal = self.spelling_requested
            if signal is not None:
                self._badge_pressed = True
                self.setCurrentIndex(index)  # current already, so opening it does not scroll the tree
                signal.emit(path)
                return
            if event.modifiers() == Qt.KeyboardModifier.NoModifier and not self.library.is_folder(index):
                self._clicked_path = path
        # a drag with Shift stretches the range; without it the selection is carried
        self.setDragEnabled(not event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        """A press on a badge never turns into a drag selection."""
        if not self._badge_pressed:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        """Open the poem clicked; a drag takes the release away, so dragging opens nothing."""
        super().mouseReleaseEvent(event)
        clicked, self._clicked_path = self._clicked_path, None
        self._badge_pressed = False
        index = self.indexAt(event.position().toPoint())
        if clicked is not None and index.isValid() and self.library.path_of(index) == clicked:
            self.file_selected.emit(clicked)

    def keyPressEvent(self, event):
        """Arrow keys open poems; Delete moves the selection to the trash."""
        if event.key() == Qt.Key.Key_Delete:
            self.delete_selected()
            return
        self._user_navigation = True
        super().keyPressEvent(event)
        self._user_navigation = False

    def dropEvent(self, event):
        """Move the dragged files and folders into the folder dropped on."""
        if event.source() is not self:
            event.ignore()
            return
        target = self._target_folder(self.indexAt(event.position().toPoint()))
        paths = self.selected_paths()
        event.setDropAction(Qt.DropAction.IgnoreAction)
        event.accept()
        self._move(paths, target)

    def delete_selected(self) -> None:
        """Move the selected files and folders to the trash after a confirmation."""
        paths = self.selected_paths()
        if not paths:
            return
        names = ", ".join(path.name for path in paths[:3]) + ("…" if len(paths) > 3 else "")
        if not ask(self, "Удалить", f"Переместить в корзину: {names}?"):
            return
        neighbor = self._neighbor_of_selection()
        for path in paths:
            if move_to_trash(path):
                self.entry_deleted.emit(path)
            else:
                QMessageBox.critical(self, "Не удалось удалить", str(path))
        self.deletion_finished.emit(neighbor)

    def _neighbor_of_selection(self) -> Path | None:
        """The row above the selection to continue from after a deletion or a move, the row below when the selection
        starts at the top.
        """
        doomed = self.selected_paths()
        rows = sorted(self.selectionModel().selectedRows(), key=lambda index: self.visualRect(index).top())
        for index, step in ((rows[0], self.indexAbove), (rows[-1], self.indexBelow)):
            neighbor = step(index)
            while neighbor.isValid() and any(self.library.path_of(neighbor).is_relative_to(path) for path in doomed):
                neighbor = step(neighbor)
            if neighbor.isValid():
                return self.library.path_of(neighbor)
        return None

    def move_selected(self) -> None:
        """Ask for a folder and move the selection into it."""
        paths = self.selected_paths()
        if not paths:
            return
        root = self.library.root
        labels = {
            _ROOT_FOLDER_LABEL if folder == root else str(folder.relative_to(root)): folder
            for folder in list_folders(root)
            if not any(folder.is_relative_to(path) for path in paths)
        }
        label, accepted = QInputDialog.getItem(self, "Переместить в…", "Папка:", list(labels), 0, False)
        if accepted:
            self._move(paths, labels[label])

    def _move(self, paths: list[Path], target: Path) -> None:
        """Move the selection and go on from the row beside the place it left, as after a deletion."""
        if not paths:
            return
        neighbor = self._neighbor_of_selection()
        moved = False
        for path in paths:
            try:
                destination = move_entry(path, target)
            except (OSError, ValueError) as error:
                QMessageBox.critical(self, "Не удалось переместить", str(error))
                break
            if destination != path:
                moved = True
                self.entry_moved.emit(path, destination)
        if moved:
            self.select_path(neighbor, silent=True)

    def _rename(self, path: Path, name: str) -> None:
        if path.is_file() and name.lower().endswith(POEM_SUFFIX):
            name = name[: -len(POEM_SUFFIX)]
        if config.get("autocorrect"):
            name = apply_to_text(name, spell_checker.restore_edits)
        taken_number = None
        exchanges = False
        number = split_number(name)[0]
        if path.is_file() and number != split_number(path.stem)[0] and number in taken_numbers(path.parent, path):
            exchanges = self._ask_how_to_take(path, number)
            if exchanges is None:
                return
            # the title is renamed first, the number is taken afterwards
            taken_number, name = number, stem_keeping_number(path, name)
        try:
            new_path = rename_entry(path, name)
        except OSError as error:
            QMessageBox.critical(self, "Не удалось переименовать", str(error))
            return
        if new_path.name != path.name:
            self.entry_moved.emit(path, new_path)
            self.select_path(new_path, silent=True)
        if taken_number is not None:
            self.number_taken.emit(new_path, taken_number, exchanges)

    def _ask_how_to_take(self, path: Path, number: int) -> bool | None:
        """Ask how to get a used number: True exchanges, False shifts the others, None gives up."""
        box = QMessageBox(self)
        box.setWindowTitle("Номер занят")
        box.setText(f"Номер {number} уже у файла «{taken_numbers(path.parent, path)[number].stem}».")
        shift_button = box.addButton("Сдвинуть следующие", QMessageBox.ButtonRole.AcceptRole)
        exchange_button = box.addButton("Поменяться номерами", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Отмена", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() not in (shift_button, exchange_button):
            return None
        return box.clickedButton() == exchange_button

    def _expand_parents(self, index) -> None:
        parent = index.parent()
        while parent.isValid():
            self.expand(parent)
            parent = parent.parent()

    def _target_folder(self, index) -> Path:
        path = self.library.path_of(index)
        return path if self.library.is_folder(index) else path.parent

    def _on_current_changed(self, current, previous) -> None:
        multiple = QApplication.keyboardModifiers() & (
            Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier
        )
        if self._user_navigation and not multiple and not self.library.is_folder(current):
            self.file_selected.emit(self.library.path_of(current))

    def _show_context_menu(self, position) -> None:
        index = self.indexAt(position)
        if index.isValid() and not self.selectionModel().isSelected(index):
            self.setCurrentIndex(index)
        folder = self._target_folder(index)
        paths = self.selected_paths() if index.isValid() else []
        has_poems = any(not is_collection(path) for path in list_poems(paths)) if paths else False
        menu = QMenu(self)
        menu.addAction(load_icon("fill/folder-add-fill.svg"), "Новая папка", partial(self.create_folder, folder))
        menu.addAction(load_icon("fill/file-add-fill.svg"), "Новое стихотворение", partial(self.create_poem, folder))
        if index.isValid():
            path = self.library.path_of(index)
            menu.addSeparator()
            if self.library.copies_of(path):
                menu.addAction(
                    load_icon("fill/file-copy-fill.svg"),
                    "Сравнить с дубликатами",
                    partial(self.compare_requested.emit, path),
                )
            if not self.library.is_folder(index) and len(paths) == 1:
                self._add_number_menu(menu, path)
            if self.library.is_folder(index):
                order_action = menu.addAction(
                    load_icon("fill/sort-asc-fill.svg"),
                    "Порядок стихов в папке…",
                    partial(self.order_requested.emit, path),
                )
                order_action.setEnabled(has_poems)
                reset_action = menu.addAction(
                    load_icon("line/refresh-line.svg"),
                    "Сбросить нумерацию",
                    partial(self.number_requested.emit, path, "reset"),
                )
                reset_action.setEnabled(has_poems)
            collection_action = menu.addAction(
                load_icon("fill/book-open-fill.svg"),
                "Собрать сборник…",
                partial(self.collection_requested.emit, paths),
            )
            collection_action.setEnabled(has_poems)
            if len(paths) == 1 and is_collection(path):
                menu.addAction(
                    load_icon("line/upload-line.svg"),
                    "Экспортировать сборник…",
                    partial(self.collection_export_requested.emit, path),
                )
            if len(paths) == 1 and not self.library.is_folder(index):
                menu.addAction(
                    load_icon("fill/external-link-fill.svg"),
                    "Открыть в программе по умолчанию",
                    partial(self.external_open_requested.emit, path),
                )
            print_action = menu.addAction(
                load_icon("line/printer-line.svg"), "Печать…", partial(self.print_requested.emit, paths)
            )
            print_action.setEnabled(has_poems or (len(paths) == 1 and is_collection(path)))
            menu.addSeparator()
            batch_action = menu.addAction(
                load_icon("fill/magic-fill.svg"),
                "Пакетная обработка…",
                partial(self.batch_requested.emit, paths),
            )
            batch_action.setEnabled(has_poems)
            menu.addSeparator()
            add_shortcut_action(
                menu,
                "Переименовать",
                "F2",
                partial(self.edit, index),
                load_icon("fill/file-edit-fill.svg"),
            )
            move_action = add_shortcut_action(
                menu,
                "Переместить в…",
                "F3",
                self.move_selected,
                load_icon("fill/folder-open-fill.svg"),
            )
            move_action.setEnabled(has_poems or self.library.is_folder(index))
            menu.addAction(
                load_icon("fill/external-link-fill.svg"),
                "Показать в папке",
                partial(show_in_file_manager, path.parent),
            )
            menu.addSeparator()
            add_shortcut_action(
                menu,
                "Удалить",
                QKeySequence.StandardKey.Delete,
                self.delete_selected,
                load_icon("fill/delete-bin-fill.svg"),
            )
        menu.exec(self.viewport().mapToGlobal(position))

    def _add_number_menu(self, menu: QMenu, path: Path) -> None:
        number_menu = menu.addMenu("Номер в папке")
        number_menu.menuAction().setIcon(load_icon("fill/font-size-2-fill.svg"))
        current = split_number(path.stem)[0]
        following = next_number(path.parent, path)
        if current is None or current != following - 1:
            number_menu.addAction(
                load_icon("fill/add-fill.svg"),
                f"Дать следующий: {following}",
                partial(self.number_requested.emit, path, "next"),
            )
        number_menu.addAction(
            load_icon("fill/hashtag-fill.svg"),
            "Выбрать номер…",
            partial(self.number_requested.emit, path, "choose"),
        )
        if current is not None:
            number_menu.addAction(
                load_icon("fill/arrow-up-fill.svg"),
                "Поменять с верхним",
                partial(self.number_requested.emit, path, "up"),
            )
            number_menu.addAction(
                load_icon("fill/arrow-down-fill.svg"),
                "Поменять с нижним",
                partial(self.number_requested.emit, path, "down"),
            )
            number_menu.addAction(
                load_icon("fill/subtract-fill.svg"),
                "Убрать номер",
                partial(self.number_requested.emit, path, "remove"),
            )
        number_menu.addSeparator()
        number_menu.addAction(
            load_icon("line/refresh-line.svg"),
            "Сбросить нумерацию всей папки",
            partial(self.number_requested.emit, path.parent, "reset"),
        )
