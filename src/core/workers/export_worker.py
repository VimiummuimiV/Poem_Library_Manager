"""Background DOCX export using separate processes for document creation."""

from pathlib import Path

from PyQt6.QtCore import QThread, pyqtSignal

from core.models import PoemOccurrence
from core.storage.export import export_unique_poems


class ExportWorker(QThread):
    """Exports unique poems without blocking the GUI process."""

    progress = pyqtSignal(int, int)
    finished_export = pyqtSignal(int, object)

    def __init__(self, groups: list[list[PoemOccurrence]], target: Path):
        super().__init__()
        self._groups = groups
        self._target = target

    def run(self):
        """Run the process-based export and return its result."""
        try:
            exported, errors = export_unique_poems(
                self._groups, self._target, self.progress.emit, self.isInterruptionRequested
            )
        except Exception as error:
            exported, errors = 0, [str(error)]
        self.finished_export.emit(exported, errors)
