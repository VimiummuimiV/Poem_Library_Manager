"""Background scan of the TXT files of a folder."""
import os
from concurrent.futures import ProcessPoolExecutor, as_completed
from multiprocessing import get_context
from pathlib import Path

from PyQt6.QtCore import QThread, pyqtSignal

from core.storage.source_scan import build_scan_groups, is_language_folder, scan_files

_FILES_PER_TASK = 10


class ScanWorker(QThread):
    """Scans TXT files in separate processes and emits the groups of found poems."""

    progress = pyqtSignal(int, int)
    status = pyqtSignal(str)
    scan_finished = pyqtSignal(object, object, int)

    def __init__(self, root: Path):
        super().__init__()
        self._root = root

    def run(self):
        """Read every TXT file below the root without running CPU-bound parsing in the GUI process."""
        files = sorted(
            (
                path for path in self._root.rglob("*")
                if path.is_file()
                and path.suffix.lower() == ".txt"
                and not path.name.startswith("~$")
                and not any(is_language_folder(part) for part in path.relative_to(self._root).parts[:-1])
            ),
            key=lambda path: str(path).casefold(),
        )
        total = len(files)
        tasks = [files[start:start + _FILES_PER_TASK] for start in range(0, total, _FILES_PER_TASK)]
        poems = []
        errors = []
        if self.isInterruptionRequested():
            return
        try:
            if tasks:
                workers = max(1, min(os.cpu_count() or 1, len(tasks)))
                with ProcessPoolExecutor(max_workers=workers, mp_context=get_context("spawn")) as pool:
                    futures = {pool.submit(scan_files, task): len(task) for task in tasks}
                    done = 0
                    for future in as_completed(futures):
                        if self.isInterruptionRequested():
                            for pending in futures:
                                pending.cancel()
                            return
                        batch_poems, batch_errors = future.result()
                        poems.extend(batch_poems)
                        errors.extend(batch_errors)
                        done += futures[future]
                        self.progress.emit(done, total)
                        self.status.emit(f"Обработано TXT-файлов: {done} из {total}")
                    if self.isInterruptionRequested():
                        return
                    groups = pool.submit(build_scan_groups, poems).result()
            else:
                groups = []
        except Exception as error:
            errors.append((self._root, f"Ошибка фоновой обработки: {error}"))
            groups = []
        if not self.isInterruptionRequested():
            self.scan_finished.emit(groups, errors, total)
