"""Background change of the page margins of many DOCX files."""

from pathlib import Path

from PyQt6.QtCore import QThread, pyqtSignal

from core.storage.batch_edit import create_backup_folder, keep_only_backup
from core.storage.docx_files import free_parsed_documents
from core.storage.margin_files import apply_margins


class MarginsWorker(QThread):
    """Writes the margins of the settings into every file that has other ones, after a backup of it."""

    progress = pyqtSignal(int)

    def __init__(self, paths: list[Path], root: Path):
        super().__init__()
        self._paths = paths
        self._root = root
        self.changed = 0
        self.errors: list[str] = []

    def run(self):
        """Go through the files one by one."""
        try:
            backup_folder = create_backup_folder()
        except OSError as error:
            self.errors.append(str(error))
            return
        for number, path in enumerate(self._paths, 1):
            if self.isInterruptionRequested():
                break
            try:
                self.changed += apply_margins(path, self._root, backup_folder)
            except Exception as error:
                self.errors.append(f"{path.name}: {error}")
            free_parsed_documents(number)
            self.progress.emit(number)
        if self.changed:
            keep_only_backup(backup_folder)
        else:
            backup_folder.rmdir()  # nothing was copied into it, the older backup stays
