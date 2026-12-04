"""Background restore of an SQLite analysis backup in a separate process."""
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path

from PyQt6.QtCore import QThread, pyqtSignal

from core.storage.backup import load_backup


class RestoreWorker(QThread):
    """Reads and reconstructs a SQLite backup outside the GUI process."""

    restored = pyqtSignal(object, str)

    def __init__(self, path: Path):
        super().__init__()
        self._path = path

    def run(self):
        """Load the backup in a spawned child process and return its groups."""
        try:
            with ProcessPoolExecutor(max_workers=1, mp_context=get_context("spawn")) as pool:
                groups = pool.submit(load_backup, self._path).result()
        except Exception as error:
            self.restored.emit(None, str(error) or type(error).__name__)
            return
        self.restored.emit(groups, "")
