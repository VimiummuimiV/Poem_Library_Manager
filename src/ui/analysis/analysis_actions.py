"""Actions of the analysis screen: choose the folder, back up, restore, export, edit source files."""
from datetime import datetime
from pathlib import Path

from PyQt6.QtCore import QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import QFileDialog, QMenu, QMessageBox

from core.state.ui_state import get_library_root, ui_state
from core.storage.backup import load_backup, save_backup
from core.storage.docx_files import PoemDocument, write_poem_document
from core.storage.library_files import POEM_SUFFIX
from core.storage.source_files import remove_poem
from core.text.poem_text import LANGUAGES, file_stem
from helpers.files import safe_filename, unique_path

_SQLITE_FILTER = "SQLite (*.sqlite3 *.db);;Все файлы (*.*)"
_SAVE_FILTER = "Word (*.docx);;Текстовые файлы (*.txt)"


class AnalysisActionsMixin:
    """The button actions of AnalysisPage."""

    def choose_root(self) -> None:
        """Choose the folder with the TXT files."""
        folder = QFileDialog.getExistingDirectory(self, "Открыть папку с TXT", self._start_dir())
        if not folder:
            return
        self.root = Path(folder)
        ui_state.set("scan_root", folder)
        self.groups = []
        self.refresh_results()
        self.preview.clear()
        self.path_label.set_full_text(folder)
        self.show_counts()
        self.status_message.emit("Папка выбрана. Нажми «Начать поиск дубликатов».")
        self.update_buttons()

    def backup_library(self) -> None:
        """Save every found poem and its copies to a SQLite file."""
        suggested = Path(self._start_dir()) / f"PoemLibrary_Backup_{datetime.now():%Y%m%d_%H%M%S}.sqlite3"
        filename, _ = QFileDialog.getSaveFileName(self, "Сохранить резервную копию", str(suggested), _SQLITE_FILTER)
        if not filename:
            return
        try:
            save_backup(Path(filename), self.groups)
        except Exception as error:
            QMessageBox.critical(self, "Ошибка резервного копирования", str(error))
            return
        self.status_message.emit(f"Резервная копия сохранена: {filename}")

    def restore_library(self) -> None:
        """Load the analysis result from a SQLite backup."""
        filename, _ = QFileDialog.getOpenFileName(self, "Восстановить из резервной копии", self._start_dir(), _SQLITE_FILTER)
        if not filename:
            return
        try:
            groups = load_backup(Path(filename))
        except Exception as error:
            QMessageBox.critical(self, "Не удалось восстановить", str(error))
            return
        self.preview.clear()
        self.load_groups(groups)
        self.status_message.emit(f"Восстановлено из {Path(filename).name}")

    def export_unique(self) -> None:
        """Export one copy of every poem to the library folder as DOCX: language, source file, poem."""
        library_root = get_library_root()
        if library_root.is_dir() and any(library_root.iterdir()):
            answer = QMessageBox.question(
                self, "Экспорт в библиотеку",
                f"В папке библиотеки уже есть файлы:\n{library_root}\n\n"
                "Добавить новые стихи к ним? Совпадающие имена получат номер (2).",
            )
            if answer != QMessageBox.StandardButton.Yes:
                return

        counts = dict.fromkeys(LANGUAGES, 0)
        errors = []
        source_folders: dict[tuple[str, Path], Path] = {}
        for group in self.groups:
            occurrence = group[0]
            key = (occurrence.language, occurrence.path)
            try:
                if key not in source_folders:
                    folder = unique_path(
                        library_root / occurrence.language, safe_filename(occurrence.path.stem, "Без названия")
                    )
                    folder.mkdir(parents=True)
                    source_folders[key] = folder
                stem = file_stem(occurrence.heading, occurrence.text)
                write_poem_document(
                    unique_path(source_folders[key], stem, POEM_SUFFIX), PoemDocument.from_occurrence(occurrence)
                )
                counts[occurrence.language] += 1
            except Exception as error:
                errors.append(f"{occurrence.path}: {error}")

        if errors:
            QMessageBox.warning(self, "Экспорт завершён с ошибками", "\n".join(errors[:10]))
        skipped = sum(len(group) - 1 for group in self.groups)
        self.status_message.emit(
            f"Экспортировано: {sum(counts.values())}, пропущено дубликатов: {skipped}. Папка: {library_root}"
        )
        self.export_finished.emit()

    def save_selected(self) -> None:
        """Save the selected poem as a DOCX or TXT file."""
        occurrence = self.selected_occurrence()
        if occurrence is None:
            return
        suggested = occurrence.path.parent / f"{file_stem(occurrence.heading, occurrence.text)}{POEM_SUFFIX}"
        filename, _ = QFileDialog.getSaveFileName(self, "Сохранить стихотворение", str(suggested), _SAVE_FILTER)
        if not filename:
            return
        destination = Path(filename)
        if destination.suffix.lower() not in (POEM_SUFFIX, ".txt"):
            destination = destination.with_suffix(POEM_SUFFIX)
        try:
            if destination.suffix.lower() == POEM_SUFFIX:
                write_poem_document(destination, PoemDocument.from_occurrence(occurrence))
            else:
                destination.write_text(occurrence.text.rstrip() + "\n", encoding="utf-8")
        except Exception as error:
            QMessageBox.critical(self, "Ошибка сохранения", str(error))
            return
        self.status_message.emit(f"Сохранено: {destination}")

    def delete_selected(self) -> None:
        """Delete the selected copy of a duplicated poem from its source TXT file."""
        item = self.results_tree.currentItem()
        occurrence = self.selected_occurrence()
        if occurrence is None or item.parent() is None:
            return
        group = next(group for group in self.groups if any(copy is occurrence for copy in group))

        answer = QMessageBox.question(
            self, "Удалить из файла",
            f"Удалить стихотворение из исходного файла?\n\n"
            f"Файл: {occurrence.path}\nБлок {occurrence.block_number}: {occurrence.heading}\n\n"
            f"Других копий останется: {len(group) - 1}.\n"
            "Перед первой правкой файла рядом создаётся его копия *.bak.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            remove_poem(occurrence)
        except Exception as error:
            QMessageBox.critical(self, "Не удалось удалить", str(error))
            return

        group[:] = [copy for copy in group if copy is not occurrence]
        for other in (copy for each_group in self.groups for copy in each_group):
            if other.path == occurrence.path and other.block_number > occurrence.block_number:
                other.block_number -= 1

        row = self.results_tree.indexOfTopLevelItem(item.parent())
        self.refresh_results()
        count = self.results_tree.topLevelItemCount()
        if count:
            self.results_tree.setCurrentItem(self.results_tree.topLevelItem(min(row, count - 1)))
        self.show_counts()
        self.update_buttons()
        self.status_message.emit(f"Удалено из {occurrence.path.name}, блок {occurrence.block_number}")

    def open_selected_folder(self) -> None:
        """Show the folder of the selected poem's source file."""
        occurrence = self.selected_occurrence()
        if occurrence is not None and not QDesktopServices.openUrl(QUrl.fromLocalFile(str(occurrence.path.parent))):
            QMessageBox.warning(self, "Не удалось открыть папку", str(occurrence.path.parent))

    def show_context_menu(self, position) -> None:
        """Offer deleting a duplicate on a right click on a copy."""
        item = self.results_tree.itemAt(position)
        if item is None or item.parent() is None:
            return
        self.results_tree.setCurrentItem(item)
        menu = QMenu(self)
        menu.addAction("Удалить дубликат из файла…", self.delete_selected)
        menu.exec(self.results_tree.viewport().mapToGlobal(position))

    def _start_dir(self) -> str:
        return str(self.root or Path.home())
