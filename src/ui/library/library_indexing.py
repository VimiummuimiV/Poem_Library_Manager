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
        return self._index_timer.isActive() or (self._index_worker is not None and self._index_worker.isRunning())

    def search_duplicates(self) -> None:
        """Compare the poems with each other now."""
        self._duplicates_requested = True
        self._start_duplicate_search()

    def apply_index(self) -> None:
        """Show the current duplicates and misspelled words everywhere."""
        has_poems = self.index.has_poems()
        self._set_poem_actions_enabled(has_poems)
        duplicates = self.index.duplicates()
        self.tree.library.set_duplicates(duplicates)
        self.tree.library.set_errors(self.index.error_counts())
        if not self.index.duplicates_ready:
            text = "Дубликаты не искались"
        else:
            text = f"Файлов с дубликатами: {len(duplicates)}" if duplicates else "Дубликатов не найдено"
        if self._duplicate_worker is None or not self._duplicate_worker.isRunning():
            self._progress_indicator.set_message(text)
        self._show_copies_of_open_poem()

    def _show_copies_of_open_poem(self) -> None:
        path = self.editor.current_path
        found = self.index.matches(path) if path else {}
        self.editor.set_copy_count(len(found))
        if path:
            self.editor.compare.describe(found, self.index.language_of)

    def shutdown(self) -> None:
        """Stop the background work."""
        self._stop_duplicate_worker()
        for worker in [*self._retired_workers, *([self._duplicate_worker] if self._duplicate_worker else [])]:
            worker.requestInterruption()
            worker.wait()
        if self._index_worker is not None:
            self._index_worker.requestInterruption()
            self._index_worker.wait()

    def _rebuild_index(self) -> None:
        """Build the index soon: requests that come together (export, folder change, focus) make one build."""
        spell_checker.set_index_lookup_pending(True)
        self._index_timer.start()

    def _build_index(self) -> None:
        if self._index_worker is not None and self._index_worker.isRunning():
            self._index_stale = True
            return
        self._stop_duplicate_worker()
        self._index_worker = IndexWorker(self._root)
        self._progress_indicator.set_busy(READING_STATUS)
        self._index_worker.status.connect(self._on_index_status)
        self._index_worker.progress.connect(self._on_index_progress)
        self._index_worker.index_ready.connect(self._on_index_ready)
        self._index_worker.finished.connect(self._on_index_finished)
        self._index_worker.start()

    def _on_index_finished(self) -> None:
        """Release deferred spell checks and refresh open sheets after the final index build."""
        if self._index_timer.isActive() or self._index_stale:
            return
        spell_checker.set_index_lookup_pending(False)
        self.editor.refresh_spelling()

    def _on_index_status(self, message: str) -> None:
        """Show the current phase of the library index build."""
        self._index_progress_title = message
        self._progress_indicator.set_busy(message)

    def _on_index_progress(self, done: int, total: int) -> None:
        self._progress_indicator.set_progress(self._index_progress_title, done, total)

    def _on_index_ready(self, entries: dict) -> None:
        self._index_worker.wait()
        if self._index_stale:
            self._index_stale = False
            self._rebuild_index()
            return
        self.index.replace(entries)
        self.apply_index()
        if self.index.has_poems() and (config.get("auto_duplicates") or self._duplicates_requested):
            self._start_duplicate_search()

    def _set_auto_duplicates(self, enabled: bool) -> None:
        config.set("auto_duplicates", enabled)
        if enabled and not self.index.duplicates_ready:
            self._start_duplicate_search()

    def _start_duplicate_search(self) -> None:
        """Compare the poems in the background; the end of the index build starts it when it is still running."""
        if self.is_indexing() or (self._duplicate_worker is not None and self._duplicate_worker.isRunning()):
            return
        self._duplicate_worker = DuplicateWorker(self.index.keys())
        self._progress_indicator.set_busy("Поиск дубликатов")
        self._duplicate_worker.progress.connect(self._on_duplicate_progress)
        self._duplicate_worker.duplicates_ready.connect(self._on_duplicates_ready)
        self._duplicate_worker.start()

    def _stop_duplicate_worker(self) -> None:
        """Ask the comparison to stop without waiting: it may be inside one long comparison, and the window must not
        freeze.
        """
        worker = self._duplicate_worker
        if worker is None or not worker.isRunning():
            return
        worker.progress.disconnect()
        worker.duplicates_ready.disconnect()
        worker.requestInterruption()
        self._retired_workers.append(worker)
        worker.finished.connect(lambda: self._retired_workers.remove(worker))
        self._duplicate_worker = None

    def _on_duplicate_progress(self, done: int, total: int) -> None:
        self._progress_indicator.set_progress("Поиск дубликатов", done, total)

    def _on_duplicates_ready(self, duplicates: DuplicateFinder) -> None:
        self._duplicate_worker.wait()
        if self.is_indexing():
            return  # the index is being built again; the comparison of the old one is out of date
        self.index.set_duplicates(duplicates)
        self.apply_index()
