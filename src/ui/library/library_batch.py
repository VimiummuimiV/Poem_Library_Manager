"""Batch changes applied to many poems at once."""

from dataclasses import asdict, replace
from functools import partial
from pathlib import Path

from PyQt6.QtWidgets import QDialog, QMessageBox

from components.timed_progress_dialog import TimedProgressDialog
from components.toast import ToastKind
from core.models import DEFAULT_FONT_FAMILY
from core.state.json_state import JsonState
from core.storage.batch_edit import BatchReview
from core.storage.library_files import list_poems
from core.text.batch_plan import BatchPlan
from core.text.find_replace import replace_finder
from core.text.rich_edit import apply_to_poem, apply_to_text
from core.workers.batch_worker import BatchWorker
from core.workers.margins_worker import MarginsWorker
from ui.dialogs.batch_dialog import BatchDialog
from ui.dialogs.question import ask

_BATCH_STATE = JsonState("batch_options.json")
_DEFAULT_BATCH_PLAN = BatchPlan(
    mixed_letters=True,
    romanian_letters=True,
    dashes=True,
    commas=True,
    ellipsis=True,
    cleanup=True,
    title_font=DEFAULT_FONT_FAMILY,
    body_font=DEFAULT_FONT_FAMILY,
)

_BATCH_TITLE = "Пакетная обработка"
_MARGINS_TITLE = "Формат и поля страницы"
_LISTED_ERRORS = 10


def _last_batch_plan() -> BatchPlan:
    """Return the last accepted plan, or the useful first-run defaults."""
    values = _BATCH_STATE.get("last_plan")
    try:
        return BatchPlan(**values) if values else _DEFAULT_BATCH_PLAN
    except TypeError:
        return _DEFAULT_BATCH_PLAN


class LibraryBatchMixin:
    """The batch actions of LibraryPage."""

    def run_batch(self, paths: list[Path], initial_plan: BatchPlan | None = None) -> None:
        """Ask which steps to apply, then apply them to the files and everything below the folders."""
        files = list_poems(paths)
        if not files:
            return
        dialog = BatchDialog(len(files), initial_plan or _last_batch_plan(), self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        plan = dialog.plan()
        _BATCH_STATE.set("last_plan", asdict(replace(plan, resave=False)))  # rewriting everything is asked for each time
        self._change_files(_BATCH_TITLE, files, plan.change, plan.new_name if plan.renames() else None, plan.resave)

    def run_batch_on_file(self, path: Path) -> None:
        """Run the batch change on the open poem with the last used settings."""
        self.run_batch([path])

    def select_language(self, language: str) -> None:
        """Select every poem written in Latin or Cyrillic."""
        paths = self.index.paths_in_language(language)
        self.tree.select_files(paths)
        self.status_message.emit(f"Выделено файлов: {len(paths)}", ToastKind.INFO)

    def convert_language(self, language: str) -> None:
        """Select every poem of one script and transliterate it into the other."""
        paths = self.index.paths_in_language(language)
        self.select_language(language)
        if paths:
            self.run_batch(paths, BatchPlan(script="Latin" if language == "Cyrillic" else "Cyrillic"))

    def replace_everywhere(self, query: str, replacement: str, match_case: bool, whole_word: bool) -> None:
        """Replace a word in every poem of the library."""
        if not self.editor.commit():
            return
        self.refresh_open_entries()
        counts = self.index.count_matches(query, match_case, whole_word)
        if not counts:
            self.status_message.emit(f"«{query}» нет ни в одном стихе библиотеки", ToastKind.WARNING)
            return
        question = f"Заменить «{query}» на «{replacement}»?\nНайдено: {sum(counts.values())}, файлов: {len(counts)}."
        question += "\n\nИсходные версии изменяемых файлов сохраняются в папке backups."
        if ask(self, "Замена во всех файлах", question):
            finder = replace_finder(query, replacement, match_case, whole_word)
            self._change_files(
                "Замена во всех файлах",
                list(counts),
                partial(apply_to_poem, find_edits=finder),
                partial(apply_to_text, find_edits=finder),
            )

    def apply_page_setup(self) -> None:
        """Show the page size and margins of the settings on the sheets and write them into every DOCX of the library.
        """
        self.editor.refresh_page_setup()
        self.collection_view.refresh_page_setup()
        if not self.editor.commit():
            return
        files = list_poems([self.tree.library.root])
        if not files:
            return
        progress = TimedProgressDialog(_MARGINS_TITLE, len(files), self)
        worker = MarginsWorker(files, self.tree.library.root)
        progress.run(worker)
        self.remember_disk_state()
        self.status_message.emit(
            f"{_MARGINS_TITLE}: изменено файлов {worker.changed} из {len(files)} за {progress.elapsed_text()}",
            ToastKind.SUCCESS,
        )
        if worker.errors:
            QMessageBox.warning(self, _MARGINS_TITLE, "Ошибки:\n" + "\n".join(worker.errors[:_LISTED_ERRORS]))

    def _change_files(self, title: str, files: list[Path], change, rename, rewrite: bool = False) -> None:
        if not self.editor.commit():
            return
        # committing may have renamed an open file
        files = [path for path in files if path.exists()]
        progress = TimedProgressDialog(title, len(files), self)
        worker = BatchWorker(files, change, rename, self.tree.library.root, rewrite)
        progress.run(worker)
        for change in worker.changed:
            self.index.set_poem(change.old_path, change.poem)  # the index still knows the old paths
        moves = [(change.old_path, change.new_path) for change in worker.changed if change.renamed]
        if moves:
            self.apply_moves(moves)
        else:
            self.apply_index()
        self.remember_disk_state()
        self.editor.reload()
        errors = worker.errors[:_LISTED_ERRORS]
        if worker.changed:
            self.batch_finished.emit(
                BatchReview(
                    title,
                    worker.changed,
                    len(files),
                    progress.elapsed_text(),
                    errors,
                    worker.backup_folder,
                    self.tree.library.root,
                )
            )
            return
        report = f"Изменено файлов: 0 из {len(files)} за {progress.elapsed_text()}"
        if errors:
            QMessageBox.warning(self, title, f"{report}.\n\nОшибки:\n" + "\n".join(errors))
        else:
            self.status_message.emit(report, ToastKind.INFO)
