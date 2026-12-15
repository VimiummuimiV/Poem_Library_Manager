"""Background change of many poem files."""

from collections.abc import Callable
from pathlib import Path

from PyQt6.QtCore import QThread, pyqtSignal

from core.models import PoemDocument
from core.storage.batch_edit import FileChange, create_backup_folder, edit_file, keep_only_backup
from core.storage.docx_files import free_parsed_documents
from core.text.spelling import spell_checker


class BatchWorker(QThread):
    """Applies one change to every file and collects what changed and what failed."""

    progress = pyqtSignal(int)

    def __init__(
        self,
        paths: list[Path],
        change: Callable[[PoemDocument], PoemDocument],
        rename: Callable[[str], str] | None,
        root: Path,
        rewrite: bool = False,
    ):
        super().__init__()
        self._paths = paths
        self._change = change
        self._rename = rename
        self._root = root
        self._rewrite = rewrite
        self.changed: list[FileChange] = []
        self.errors: list[str] = []
        self.backup_folder: Path | None = None

    def run(self):
        """Change the files one by one."""
        spell_checker.wait_until_loaded()  # the transliteration chooses between readings by the dictionary
        try:
            self.backup_folder = create_backup_folder()
        except OSError as error:
            self.errors.append(str(error))
            return
        for number, path in enumerate(self._paths, 1):
            if self.isInterruptionRequested():
                break
            try:
                change = edit_file(path, self._change, self._rename, self._root, self.backup_folder, self._rewrite)
                if change is not None:
                    self.changed.append(change)
            except Exception as error:
                self.errors.append(f"{path.name}: {error}")
            free_parsed_documents(number)
            self.progress.emit(number)
        if any(self.backup_folder.iterdir()):
            keep_only_backup(self.backup_folder)
        else:
            self.backup_folder.rmdir()  # nothing was copied into it, the older backup stays
