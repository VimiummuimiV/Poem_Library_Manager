"""Background build of the library index."""

from concurrent.futures import as_completed
from concurrent.futures.process import BrokenProcessPool
from pathlib import Path

from PyQt6.QtCore import QThread, pyqtSignal

from core.storage.library_files import list_poems
from core.storage.library_index import IndexEntry, check_spelling, read_entries
from core.text.spelling import spell_checker
from core.text.suggestion_search import dictionary_pool, forget_pool, is_ready, look_up
from helpers.processes import in_chunks, spawn_pool

# a multiple of the interval of free_parsed_documents
_FILES_PER_TASK = 20
_WORDS_PER_TASK = 4000


class IndexWorker(QThread):
    """Reads every poem file of the library on all processor cores and emits the index entries."""

    progress = pyqtSignal(int, int)
    status = pyqtSignal(str)
    index_ready = pyqtSignal(object)

    def __init__(self, root: Path):
        super().__init__()
        self._root = root

    def run(self):
        """Build the index entry of every DOCX file below the root, with the words the dictionary does not know."""
        files = list_poems([self._root])
        self.status.emit("Чтение стихотворений")
        spell_checker.wait_until_loaded()
        self._start_dictionary_process()
        entries = self._read_in_processes(files)
        if entries is None or self.isInterruptionRequested():
            return
        self.status.emit("Проверка орфографии")
        looked_up = self._look_up_in_process(entries)
        report = None if looked_up else self.progress.emit
        if not check_spelling(entries.values(), report, self.isInterruptionRequested):
            return
        self.index_ready.emit({path: entries[path] for path in files if path in entries})

    @staticmethod
    def _start_dictionary_process() -> None:
        """Let the process with the dictionary load it while the files are read, when its path is already known."""
        if (pool := dictionary_pool()) is not None:
            try:
                pool.submit(is_ready)
            except (BrokenProcessPool, RuntimeError, OSError):
                forget_pool()

    def _look_up_in_process(self, entries: dict[Path, IndexEntry]) -> bool:
        """Look the words of the library up in the process with the dictionary and let the checker of the window
        learn the results. The lookups are pure Python: in this thread they held the interpreter lock of the window for
        seconds. False when the process cannot be used, the check then looks the words up here.
        """
        pool = dictionary_pool()
        if pool is None:
            return False
        words = list(set().union(*(entry.words for entry in entries.values())))
        chunks = in_chunks(words, _WORDS_PER_TASK)
        try:
            futures = [pool.submit(look_up, chunk) for chunk in chunks]
            for done, future in enumerate(futures, 1):
                if self.isInterruptionRequested():
                    break
                spell_checker.learn(future.result())
                self.progress.emit(min(done * _WORDS_PER_TASK, len(words)), len(words))
        except (BrokenProcessPool, RuntimeError, OSError):
            forget_pool()
            return False
        for future in futures:
            future.cancel()
        return True

    def _read_in_processes(self, files: list[Path]) -> dict[Path, IndexEntry] | None:
        """Read the files in separate processes, which do not share the interpreter lock with the window; None when
        stopped.
        """
        tasks = in_chunks(files, _FILES_PER_TASK)
        entries: dict[Path, IndexEntry] = {}
        try:
            with spawn_pool(len(tasks)) as pool:
                futures = {pool.submit(read_entries, task): len(task) for task in tasks}
                done = 0
                for future in as_completed(futures):
                    if self.isInterruptionRequested():
                        pool.shutdown(wait=True, cancel_futures=True)
                        return None
                    entries.update(future.result())
                    done += futures[future]
                    self.progress.emit(done, len(files))
        except (BrokenProcessPool, OSError):
            return read_entries(files)
        return entries
