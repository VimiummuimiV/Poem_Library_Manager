"""Background comparison of the library poems with each other."""
from pathlib import Path

from PyQt6.QtCore import QThread, pyqtSignal

from core.text.duplicates import DuplicateFinder


class DuplicateWorker(QThread):
    """Compares every poem key with the others and emits the finder that holds the result."""

    progress = pyqtSignal(int, int)
    duplicates_ready = pyqtSignal(object)

    def __init__(self, keys: dict[Path, str]):
        super().__init__()
        self._keys = keys

    def run(self):
        """Add the keys one by one; each is compared with those before it."""
        finder = DuplicateFinder()
        for number, (path, key) in enumerate(self._keys.items(), 1):
            if self.isInterruptionRequested():
                return
            finder.add(path, key)
            self.progress.emit(number, len(self._keys))
        self.duplicates_ready.emit(finder)
