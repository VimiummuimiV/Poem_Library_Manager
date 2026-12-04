"""Background build of the library index."""
import os
from concurrent.futures import ProcessPoolExecutor, as_completed
from concurrent.futures.process import BrokenProcessPool
from multiprocessing import get_context
from pathlib import Path

from PyQt6.QtCore import QThread, pyqtSignal

from core.storage.library_files import list_poems
from core.storage.library_index import IndexEntry, check_spelling, read_entries
from core.text.spelling import spell_checker

# a multiple of the interval of free_parsed_documents
_FILES_PER_TASK = 20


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
        entries = self._read_in_processes(files)
        if entries is None or self.isInterruptionRequested():
            return
        self.status.emit("Проверка орфографии")
        spell_checker.wait_until_loaded()
        if not check_spelling(entries.values(), self.progress.emit, self.isInterruptionRequested):
            return
        self.index_ready.emit({path: entries[path] for path in files if path in entries})

    def _read_in_processes(self, files: list[Path]) -> dict[Path, IndexEntry] | None:
        """Read the files in separate processes, which do not share the interpreter lock with the window; None when stopped."""
        tasks = [files[start:start + _FILES_PER_TASK] for start in range(0, len(files), _FILES_PER_TASK)]
        entries: dict[Path, IndexEntry] = {}
        try:
            # "spawn": a process forked from a Qt application is unsafe
            with ProcessPoolExecutor(max_workers=max(1, min(os.cpu_count() or 1, len(tasks))), mp_context=get_context("spawn")) as pool:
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
