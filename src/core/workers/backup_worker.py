"""The common course of the background changes of many files, each after a copy of it."""

from pathlib import Path

from PyQt6.QtCore import QThread, pyqtSignal

from core.storage.batch_edit import create_backup_folder, keep_only_backup
from core.storage.docx_files import free_parsed_documents


class BackupWorker(QThread):
    """Goes through the files one by one and keeps the backup folder only when something was copied into it."""

    progress = pyqtSignal(int)

    def __init__(self, paths: list[Path], root: Path):
        super().__init__()
        self._paths = paths
        self._root = root
        self.errors: list[str] = []
        self.backup_folder: Path | None = None

    def run(self):
        """Change the files one by one."""
        try:
            self.backup_folder = create_backup_folder()
        except OSError as error:
            self.errors.append(str(error))
            return
        for number, path in enumerate(self._paths, 1):
            if self.isInterruptionRequested():
                break
            try:
                self._change_file(path)
            except Exception as error:
                self.errors.append(f"{path.name}: {error}")
            free_parsed_documents(number)
            self.progress.emit(number)
        if any(self.backup_folder.iterdir()):
            keep_only_backup(self.backup_folder)
        else:
            self.backup_folder.rmdir()  # nothing was copied into it, the older backup stays

    def _change_file(self, path: Path) -> None:
        """Change one file, copying it into self.backup_folder first."""
        raise NotImplementedError
