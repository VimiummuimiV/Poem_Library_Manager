"""Background change of the page margins of many DOCX files."""

from pathlib import Path

from core.storage.margin_files import apply_margins
from core.workers.backup_worker import BackupWorker


class MarginsWorker(BackupWorker):
    """Writes the margins of the settings into every file that has other ones, after a backup of it."""

    def __init__(self, paths: list[Path], root: Path):
        super().__init__(paths, root)
        self.changed = 0

    def _change_file(self, path: Path) -> None:
        self.changed += apply_margins(path, self._root, self.backup_folder)
