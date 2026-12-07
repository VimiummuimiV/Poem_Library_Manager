"""Ordering poems by numbers and compiling them into collections."""
from pathlib import Path

from PyQt6.QtWidgets import QMessageBox

from components.timed_progress_dialog import TimedProgressDialog
from core.state import collection_sources
from core.storage.collection_files import (
    COLLECTION_PREFIX, COLLECTIONS_FOLDER, CollectionOptions, is_collection, write_collection,
)
from core.storage.library_files import list_poems
from core.storage.numbering import (
    apply_numbers, next_number, numbers_to_exchange, numbers_to_insert, numbers_to_swap, ordered_poems,
    split_number, taken_numbers,
)
from core.workers.book_export_worker import BookExportWorker
from helpers.files import natural_key, show_in_file_manager
from ui.dialogs.book_export_dialog import BookExportDialog
from ui.dialogs.collection_dialog import CollectionDialog
from ui.dialogs.number_dialog import NumberDialog
from ui.dialogs.order_dialog import OrderDialog

_EXPORT_TITLE = "Экспорт сборника"


class LibraryOrderMixin:
    """The numbering and collection actions of LibraryPage."""

    def change_number(self, path: Path, action: str) -> None:
        """Change the number of a poem (next, choose, up, down, remove) or reset those of a folder."""
        if action == "reset":
            self.reset_numbering(path)
            return
        path = self._committed(path)
        if path is None:
            return
        if action == "next":
            numbers = {path: next_number(path.parent, path)}
        elif action == "choose":
            dialog = NumberDialog(path, self)
            if not dialog.exec():
                return
            self.take_number(path, dialog.number(), dialog.exchanges())
            return
        elif action == "remove":
            numbers = {path: None}
        else:
            numbers = numbers_to_swap(path, -1 if action == "up" else 1)
        self._renumber(numbers)

    def take_number(self, path: Path, number: int, exchanges: bool) -> None:
        """Give a poem a used number, shifting the others or exchanging with its owner."""
        path = self._committed(path)
        if path is not None:
            choose = numbers_to_exchange if exchanges else numbers_to_insert
            self._renumber(choose(path, number))

    def reset_numbering(self, folder: Path) -> None:
        """Remove the numbers of all poems of a folder, to number them anew."""
        if not self.editor.commit():
            return
        numbered = taken_numbers(folder)
        if not numbered:
            QMessageBox.information(self, "Сбросить нумерацию", "В этой папке нет номеров.")
            return
        answer = QMessageBox.question(
            self, "Сбросить нумерацию", f"Убрать номера у стихов в папке «{folder.name}»?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No,
        )
        if answer == QMessageBox.StandardButton.Yes:
            self._renumber({path: None for path in ordered_poems(folder) if split_number(path.stem)[0] is not None})

    def order_folder(self, folder: Path) -> None:
        """Let the user drag the poems of a folder into order."""
        if not self.editor.commit():
            return
        poems = [path for path in ordered_poems(folder) if not is_collection(path)]
        if not poems:
            QMessageBox.information(self, "Порядок стихов", "В этой папке нет стихов.")
            return
        dialog = OrderDialog(folder, poems, self)
        if dialog.exec():
            self._renumber(dialog.numbers())

    def create_collection(self, paths: list[Path]) -> None:
        """Compile the selected poems and the poems of the selected folders."""
        if not self.editor.commit():
            return
        existing = [path for path in paths if path.exists()]
        sources = sorted(
            (path for path in list_poems(existing) if not is_collection(path)),
            key=lambda path: [natural_key(part) for part in path.parts],
        )
        if not sources:
            QMessageBox.information(self, "Сборник", "Среди выбранного нет стихов.")
            return
        root = self.tree.library.root
        if len(existing) == 1 and existing[0].is_dir():
            base = existing[0]
        else:
            parents = {path.parent for path in sources}
            base = parents.pop() if len(parents) == 1 else root
        name = f"{COLLECTION_PREFIX} — {base.name}"
        dialog = CollectionDialog(root, sources, base / COLLECTIONS_FOLDER, name, CollectionOptions(), parent=self)
        if dialog.exec():
            self._build_collection(dialog.target(), dialog.name(), dialog.sources(), dialog.options())

    def edit_collection(self, path: Path) -> None:
        """Change the poems, the order or the look of a collection."""
        recipe = collection_sources.recall(path)
        if recipe is None or not self.editor.commit():
            return
        sources, options = recipe
        dialog = CollectionDialog(
            self.tree.library.root, [source for source in sources if source.is_file()], path.parent,
            path.stem, options, existing=path, parent=self,
        )
        if dialog.exec():
            name = self._collection_name(path)
            self._build_collection(path, name, dialog.sources(), dialog.options())

    def rebuild_collection(self, path: Path) -> None:
        """Compile a collection again from the current text of its poems."""
        recipe = collection_sources.recall(path)
        if recipe is None or not self.editor.commit():
            return
        sources, options = recipe
        missing = [source for source in sources if not source.is_file()]
        if missing:
            listed = "\n".join(str(source) for source in missing[:10])
            answer = QMessageBox.question(
                self, "Сборник", f"Не найдено файлов: {len(missing)}.\n{listed}\n\nСобрать без них?"
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        found = [source for source in sources if source.is_file()]
        self._build_collection(path, self._collection_name(path), found, options)

    def export_collection(self, path: Path) -> None:
        """Write a collection in other formats (PDF, IDML, EPUB, FB2, HTML, TXT) into a folder."""
        dialog = BookExportDialog(path, parent=self)
        if not dialog.exec():
            return
        keys = dialog.keys()
        worker = BookExportWorker(path, self._collection_name(path), dialog.folder(), keys, dialog.options())
        progress = TimedProgressDialog(_EXPORT_TITLE, len(keys), self)
        worker.progress.connect(progress.setValue)
        worker.finished.connect(progress.accept)
        worker.start()
        progress.exec()
        worker.wait()
        if worker.errors:
            QMessageBox.warning(self, _EXPORT_TITLE, "Ошибки:\n" + "\n".join(worker.errors))
        if worker.written:
            self.status_message.emit(f"Экспорт: файлов {len(worker.written)} за {progress.elapsed_text()}, папка {dialog.folder()}")
            show_in_file_manager(dialog.folder())

    def _collection_name(self, path: Path) -> str:
        """The heading of an existing collection: its file name without the _1 ending."""
        name, separator, number = path.stem.rpartition("_")
        return name if separator and number.isdecimal() else path.stem

    def _build_collection(self, path: Path, name: str, sources: list[Path], options: CollectionOptions) -> None:
        try:
            write_collection(path, name, sources, options)
        except Exception as error:
            QMessageBox.critical(self, "Не удалось собрать сборник", str(error))
            return
        collection_sources.remember(path, sources, options)
        self.tree.refresh()
        self.show_collection(path)
        self.tree.select_path(path, silent=True)
        self.status_message.emit(f"Сборник готов: {path}")

    def _committed(self, path: Path) -> Path | None:
        """Save the open poem first; returns the path of the file afterwards, None when cancelled."""
        was_open = path == self.editor.current_path
        if not self.editor.commit():
            return None
        return self.editor.current_path if was_open else path

    def _renumber(self, numbers: dict[Path, int | None]) -> None:
        try:
            moves = apply_numbers(numbers)
        except OSError as error:
            QMessageBox.critical(self, "Не удалось переименовать", str(error))
            self.reload()
            return
        selected = self.tree.selected_paths()
        self.apply_renames(moves)
        renamed = dict(moves)
        if len(selected) == 1 and selected[0] in renamed:
            self.tree.select_path(renamed[selected[0]], silent=True)
