"""Background change of many poem files."""
from pathlib import Path

from PyQt6.QtCore import QThread, pyqtSignal

from core.storage.batch_edit import create_backup_folder, edit_file
from core.storage.docx_files import free_parsed_documents
from core.text.rich_edit import EditFinder


class BatchWorker(QThread):
    """Applies one change to every file and collects what changed and what failed."""

    progress = pyqtSignal(int)

    def __init__(self, paths: list[Path], find_edits: EditFinder, rename: bool, root: Path):
        super().__init__()
        self._paths = paths
        self._find_edits = find_edits
        self._rename = rename
        self._root = root
        self.changed: list[tuple[Path, Path]] = []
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
                return
            try:
                new_path = edit_file(path, self._find_edits, self._rename, self._root, self.backup_folder)
                if new_path is not None:
                    self.changed.append((path, new_path))
            except Exception as error:
                self.errors.append(f"{path.name}: {error}")
            free_parsed_documents(number)
            self.progress.emit(number)
