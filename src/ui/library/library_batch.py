"""Changing many poems at once: transliteration, dashes and replace in every file."""
from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QMessageBox, QProgressDialog

from core.storage.library_files import list_poems
from core.storage.poem_files import read_poem
from core.text.find_replace import replace_finder
from core.text.punctuation import punctuation_edits
from core.text.rich_edit import EditFinder
from core.text.transliteration import cyrillic_edits, latin_edits
from core.workers.batch_worker import BatchWorker

# kind: (dialog title, finder, whether file names change too)
_BATCH_KINDS = {
    "latin": ("Транслитерация в латиницу", latin_edits, True),
    "cyrillic": ("Транслитерация в кириллицу", cyrillic_edits, True),
    "punctuation": ("Исправление тире/дефисов и запятых", punctuation_edits, False),
}
_LISTED_ERRORS = 10


class LibraryBatchMixin:
    """The batch actions of LibraryPage."""

    def run_batch(self, paths: list[Path], kind: str) -> None:
        """Apply one of the batch changes to the files and everything below the folders."""
        title, find_edits, rename = _BATCH_KINDS[kind]
        files = list_poems(paths)
        if files and self._confirm(title, f"Файлов: {len(files)}. Продолжить?"):
            self._change_files(title, files, find_edits, rename)

    def select_language(self, language: str) -> None:
        """Select every poem written in Latin or Cyrillic."""
        paths = self.index.paths_in_language(language)
        self.tree.select_files(paths)
        self.status_message.emit(f"Выделено файлов: {len(paths)}")

    def convert_language(self, language: str) -> None:
        """Select every poem of one script and transliterate it into the other."""
        paths = self.index.paths_in_language(language)
        self.select_language(language)
        if paths:
            self.run_batch(paths, "latin" if language == "Cyrillic" else "cyrillic")

    def replace_everywhere(self, query: str, replacement: str, match_case: bool, whole_word: bool) -> None:
        """Replace a word in every poem of the library."""
        if not self.editor.commit():
            return
        self.refresh_open_entries()
        counts = self.index.count_matches(query, match_case, whole_word)
        if not counts:
            QMessageBox.information(self, "Замена во всех файлах", f"«{query}» нет ни в одном стихе библиотеки.")
            return
        question = (
            f"Заменить «{query}» на «{replacement}»?\n"
            f"Найдено: {sum(counts.values())}, файлов: {len(counts)}."
        )
        if self._confirm("Замена во всех файлах", question):
            finder = replace_finder(query, replacement, match_case, whole_word)
            self._change_files("Замена во всех файлах", list(counts), finder, True)

    def _confirm(self, title: str, question: str) -> bool:
        answer = QMessageBox.question(
            self, title, f"{question}\n\nИсходные версии изменяемых файлов сохраняются в папке backups.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No,
        )
        return answer == QMessageBox.StandardButton.Yes

    def _change_files(self, title: str, files: list[Path], find_edits: EditFinder, rename: bool) -> None:
        if not self.editor.commit():
            return
        # committing may have renamed an open file
        files = [path for path in files if path.exists()]
        progress = QProgressDialog(title, "", 0, len(files), self)
        progress.setCancelButton(None)
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setMinimumDuration(0)
        progress.setAutoClose(False)
        progress.setAutoReset(False)
        worker = BatchWorker(files, find_edits, rename, self.tree.library.root)
        worker.progress.connect(progress.setValue)
        worker.finished.connect(progress.accept)
        worker.start()
        progress.exec()
        worker.wait()

        self.apply_moves([(old, new) for old, new in worker.changed if old != new])
        for _, new in worker.changed:
            try:
                self.index.set_poem(new, read_poem(new))
            except Exception as error:
                worker.errors.append(f"{new.name}: {error}")
        self.editor.reload()
        self.apply_duplicates()
        report = f"Изменено файлов: {len(worker.changed)} из {len(files)}."
        if worker.changed:
            report += f"\nКопии оригиналов: {worker.backup_folder}"
        if worker.errors:
            report += "\n\nОшибки:\n" + "\n".join(worker.errors[:_LISTED_ERRORS])
        QMessageBox.information(self, title, report)
