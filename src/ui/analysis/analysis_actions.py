"""Actions of the analysis screen: choose the folder, back up, restore, export, edit source files."""

from datetime import datetime
from pathlib import Path

from PyQt6.QtCore import QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import QFileDialog, QMenu, QMessageBox

from components.icon_button import load_icon
from components.toast import ToastKind
from core.models import PoemDocument
from core.state.ui_state import ui_state
from core.storage.backup import save_backup
from core.storage.poem_files import POEM_SUFFIX, TEXT_SUFFIX, write_poem
from core.storage.source_files import remove_poem
from core.text.poem_text import file_stem
from core.workers.export_worker import ExportWorker
from core.workers.restore_worker import RestoreWorker
from ui.dialogs.export_dialog import ExportDialog
from ui.dialogs.question import ask

_SQLITE_FILTER = "База данных SQLite (*.db *.sqlite3 *.sqlite);;Все файлы (*.*)"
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
        self.status_message.emit("Папка выбрана. Нажми «Начать поиск дубликатов».", ToastKind.INFO)
        self.update_buttons()

    def backup_library(self) -> None:
        """Save every found poem and its copies to a SQLite file."""
        suggested = Path(self._start_dir()) / f"Poem_Library_Manager_Backup_{datetime.now():%Y%m%d_%H%M%S}.db"
        filename, _ = QFileDialog.getSaveFileName(self, "Сохранить резервную копию", str(suggested), _SQLITE_FILTER)
        if not filename:
            return
        try:
            save_backup(Path(filename), self.groups)
        except Exception as error:
            QMessageBox.critical(self, "Ошибка резервного копирования", str(error))
            return
        self.status_message.emit(f"Резервная копия сохранена: {filename}", ToastKind.SUCCESS)

    def restore_library(self) -> None:
        """Load the analysis result from a SQLite backup in the background."""
        filename, _ = QFileDialog.getOpenFileName(
            self, "Восстановить из резервной копии", self._start_dir(), _SQLITE_FILTER
        )
        if not filename or (self.restore_worker is not None and self.restore_worker.isRunning()):
            return
        self.progress_indicator.set_busy("Восстановление библиотеки из SQLite")
        self.restore_source = Path(filename)
        self.restore_worker = RestoreWorker(self.restore_source)
        self.restore_worker.restored.connect(self._restore_finished)
        self.restore_worker.finished.connect(self._restore_worker_finished)
        self.restore_worker.start()
        self.update_buttons()

    def _restore_finished(self, groups, error: str) -> None:
        """Apply a restored backup after its background read finishes."""
        self.progress_indicator.finish()
        if error:
            QMessageBox.critical(self, "Не удалось восстановить", error)
        else:
            self.preview.clear()
            self.load_groups(groups)
            message = f"Восстановлено из {self.restore_source.name}"
            self.status_message.emit(message, ToastKind.SUCCESS)

    def _restore_worker_finished(self) -> None:
        """Release the completed restore worker on the GUI thread."""
        self.restore_worker = None
        self.restore_source = None
        self.update_buttons()

    def export_unique(self) -> None:
        """Ask for a folder and export one copy of every poem in background processes."""
        dialog = ExportDialog(self.root, self)
        if not dialog.exec():
            return
        folder = dialog.folder()
        if self.export_worker is not None and self.export_worker.isRunning():
            return
        self.progress_indicator.set_busy("Создание DOCX-файлов")
        self.export_folder = folder
        self.export_open_in_library = dialog.open_in_library()
        self.export_worker = ExportWorker(self.groups, folder)
        self.export_worker.progress.connect(self._update_export_progress)
        self.export_worker.finished_export.connect(self._export_finished)
        self.export_worker.finished.connect(self._export_worker_finished)
        self.export_worker.start()
        self.update_buttons()

    def _update_export_progress(self, current: int, total: int) -> None:
        """Show the number of DOCX files exported so far."""
        self.progress_indicator.set_progress("Создание DOCX-файлов", current, total)

    def _export_finished(self, exported: int, errors: list[str]) -> None:
        """Report the completed background export."""
        self.progress_indicator.finish()
        if errors:
            QMessageBox.warning(self, "Экспорт завершён с ошибками", "\n".join(errors[:10]))
        skipped = sum(len(group) - 1 for group in self.groups)
        self.status_message.emit(
            f"Экспортировано: {exported}, пропущено дубликатов: {skipped}. Папка: {self.export_folder}",
            ToastKind.WARNING if errors else ToastKind.SUCCESS,
        )
        self.export_finished.emit(self.export_folder, self.export_open_in_library)

    def _export_worker_finished(self) -> None:
        """Release the completed export worker on the GUI thread."""
        self.export_worker = None
        self.export_folder = None
        self.update_buttons()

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
        if destination.suffix.lower() not in (POEM_SUFFIX, TEXT_SUFFIX):
            destination = destination.with_suffix(POEM_SUFFIX)
        try:
            write_poem(destination, PoemDocument.from_occurrence(occurrence))
        except Exception as error:
            QMessageBox.critical(self, "Ошибка сохранения", str(error))
            return
        self.status_message.emit(f"Сохранено: {destination}", ToastKind.SUCCESS)

    def delete_selected(self) -> None:
        """Delete the selected copy of a duplicated poem from its source TXT file."""
        item = self.results_tree.currentItem()
        occurrence = self.selected_occurrence()
        if occurrence is None or item.parent() is None:
            return
        group = next(group for group in self.groups if any(copy is occurrence for copy in group))

        question = (
            f"Удалить стихотворение из исходного файла?\n\n"
            f"Файл: {occurrence.path}\nБлок {occurrence.block_number}: {occurrence.heading}\n\n"
            f"Других копий останется: {len(group) - 1}.\n"
            "Перед первой правкой файла рядом создаётся его копия *.bak."
        )
        if not ask(self, "Удалить из файла", question):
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
        self.status_message.emit(
            f"Удалено из {occurrence.path.name}, блок {occurrence.block_number}", ToastKind.SUCCESS
        )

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
        menu.addAction(
            load_icon("fill/delete-bin-fill.svg"),
            "Удалить дубликат из файла…",
            self.delete_selected,
        )
        menu.exec(self.results_tree.viewport().mapToGlobal(position))

    def _start_dir(self) -> str:
        return str(self.root or Path.home())
