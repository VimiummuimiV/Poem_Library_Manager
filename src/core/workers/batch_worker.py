"""Background change of many poem files."""

from collections.abc import Callable
from pathlib import Path

from core.models import PoemDocument
from core.storage.batch_edit import FileChange, edit_file
from core.text.spelling import spell_checker
from core.workers.backup_worker import BackupWorker


class BatchWorker(BackupWorker):
    """Applies one change to every file and collects what changed and what failed."""

    def __init__(
        self,
        paths: list[Path],
        change: Callable[[PoemDocument], PoemDocument],
        rename: Callable[[str], str] | None,
        root: Path,
        rewrite: bool = False,
    ):
        super().__init__(paths, root)
        self._change = change
        self._rename = rename
        self._rewrite = rewrite
        self.changed: list[FileChange] = []

    def run(self):
        spell_checker.wait_until_loaded()  # the transliteration chooses between readings by the dictionary
        super().run()

    def _change_file(self, path: Path) -> None:
        change = edit_file(path, self._change, self._rename, self._root, self.backup_folder, self._rewrite)
        if change is not None:
            self.changed.append(change)
