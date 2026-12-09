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
        """Compare all keys on every processor core; the native comparison does not hold the GUI's lock."""
        finder = DuplicateFinder()
        if finder.add_all(self._keys, self.progress.emit, self.isInterruptionRequested):
            self.duplicates_ready.emit(finder)
