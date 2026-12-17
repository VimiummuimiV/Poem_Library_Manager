"""The background work of the library page: building the index and comparing the poems for duplicates."""

from core.text.duplicates import DuplicateFinder
from core.text.spelling import spell_checker
from core.workers.duplicate_worker import DuplicateWorker
from core.workers.index_worker import READING_STATUS, IndexWorker
from settings.config import config


class LibraryIndexingMixin:
    """The index of LibraryPage, which declares the workers, their timer and flags, the tree and the editor."""

    def is_indexing(self) -> bool:
        """True while the index is still being built, so search results may be incomplete."""
        return self.index_timer.isActive() or (self.index_worker is not None and self.index_worker.isRunning())

    def search_duplicates(self) -> None:
        """Compare the poems with each other now."""
        self.duplicates_requested = True
        self._start_duplicate_search()

    def apply_index(self) -> None:
        """Show the current duplicates and misspelled words everywhere."""
        has_poems = self.index.has_poems()
        self.set_poem_actions_enabled(has_poems)
        duplicates = self.index.duplicates()
        self.tree.library.set_duplicates(duplicates)
        self.tree.library.set_errors(self.index.error_counts())
        if not self.index.duplicates_ready:
            text = "Дубликаты не искались"
        else:
            text = f"Файлов с дубликатами: {len(duplicates)}" if duplicates else "Дубликатов не найдено"
        if self.duplicate_worker is None or not self.duplicate_worker.isRunning():
            self.progress_indicator.set_message(text)
        self.show_copies_of_open_poem()

    def show_copies_of_open_poem(self) -> None:
        path = self.editor.current_path
        found = self.index.matches(path) if path else {}
        self.editor.set_copy_count(len(found))
        if path:
            self.editor.compare.describe(found, self.index.language_of)

    def shutdown(self) -> None:
        """Stop the background work."""
        self._stop_duplicate_worker()
        for worker in [*self.retired_workers, *([self.duplicate_worker] if self.duplicate_worker else [])]:
            worker.requestInterruption()
            worker.wait()
        if self.index_worker is not None:
            self.index_worker.requestInterruption()
            self.index_worker.wait()

    def rebuild_index(self) -> None:
        """Build the index soon: requests that come together (export, folder change, focus) make one build."""
        spell_checker.set_index_lookup_pending(True)
        self.index_timer.start()

    def build_index(self) -> None:
        if self.index_worker is not None and self.index_worker.isRunning():
            self.index_stale = True
            return
        self._stop_duplicate_worker()
        self.remember_disk_state()  # what is written later than this is read again by the watch
        self.index_worker = IndexWorker(self.root)
        self.progress_indicator.set_busy(READING_STATUS)
        self.index_worker.status.connect(self._on_index_status)
        self.index_worker.progress.connect(self._on_index_progress)
        self.index_worker.index_ready.connect(self._on_index_ready)
        self.index_worker.finished.connect(self._on_index_finished)
        self.index_worker.start()

    def _on_index_finished(self) -> None:
        """Release deferred spell checks and refresh open sheets after the final index build."""
        if self.index_timer.isActive() or self.index_stale:
            return
        spell_checker.set_index_lookup_pending(False)
        self.editor.refresh_spelling()

    def _on_index_status(self, message: str) -> None:
        """Show the current phase of the library index build."""
        self.index_progress_title = message
        self.progress_indicator.set_busy(message)

    def _on_index_progress(self, done: int, total: int) -> None:
        self.progress_indicator.set_progress(self.index_progress_title, done, total)

    def _on_index_ready(self, entries: dict) -> None:
        self.index_worker.wait()
        if self.index_stale:
            self.index_stale = False
            self.rebuild_index()
            return
        self.index.replace(entries)
        self.note_edits_from_elsewhere(entries)
        self.apply_index()
        if self.index.has_poems() and (config.get("auto_duplicates") or self.duplicates_requested):
            self._start_duplicate_search()

    def set_auto_duplicates(self, enabled: bool) -> None:
        config.set("auto_duplicates", enabled)
        if enabled and not self.index.duplicates_ready:
            self._start_duplicate_search()

    def _start_duplicate_search(self) -> None:
        """Compare the poems in the background; the end of the index build starts it when it is still running."""
        if self.is_indexing() or (self.duplicate_worker is not None and self.duplicate_worker.isRunning()):
            return
        self.duplicate_worker = DuplicateWorker(self.index.keys())
        self.progress_indicator.set_busy("Поиск дубликатов")
        self.duplicate_worker.progress.connect(self._on_duplicate_progress)
        self.duplicate_worker.duplicates_ready.connect(self._on_duplicates_ready)
        self.duplicate_worker.start()

    def _stop_duplicate_worker(self) -> None:
        """Ask the comparison to stop without waiting: it may be inside one long comparison, and the window must not
        freeze.
        """
        worker = self.duplicate_worker
        if worker is None or not worker.isRunning():
            return
        worker.progress.disconnect()
        worker.duplicates_ready.disconnect()
        worker.requestInterruption()
        self.retired_workers.append(worker)
        worker.finished.connect(lambda: self.retired_workers.remove(worker))
        self.duplicate_worker = None

    def _on_duplicate_progress(self, done: int, total: int) -> None:
        self.progress_indicator.set_progress("Поиск дубликатов", done, total)

    def _on_duplicates_ready(self, duplicates: DuplicateFinder) -> None:
        self.duplicate_worker.wait()
        if self.is_indexing():
            return  # the index is being built again; the comparison of the old one is out of date
        self.index.set_duplicates(duplicates)
        self.apply_index()
