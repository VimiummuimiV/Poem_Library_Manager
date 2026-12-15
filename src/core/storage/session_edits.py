"""The poems edited by hand while the program is open, each with a copy of how it was before the first edit."""

import os
import shutil
from dataclasses import dataclass
from pathlib import Path

from core.models import PoemDocument
from core.storage.batch_edit import FileChange, backup_file
from core.storage.library_index import moved_path
from core.storage.poem_files import read_poem
from helpers.data import get_data_dir
from helpers.files import file_stamp

_FOLDER_NAME = "session_edits"


@dataclass
class SessionEdit:
    """A poem edited by hand: where it is now and was first, its original copy and what this program wrote last."""

    path: Path
    first_path: Path
    root: Path
    backup: Path
    written: tuple[str, str]  # title and text of the last write; empty until the first one is done
    stamp: tuple[int, int] | None


def _key(path: Path) -> str:
    return os.path.normcase(path)  # Windows paths compare ignoring case


class SessionEdits:
    """Follows the saves of the sheets. A file that another program, such as Syncthing, wrote after the last save is no
    longer a hand edit of this session: its record is dropped, and the next save starts a new one.
    """

    def __init__(self):
        self._edits: dict[str, SessionEdit] = {}
        self._folder: Path | None = None
        self._copies = 0

    @property
    def folder(self) -> Path | None:
        """The folder of the original copies, None before the first edit."""
        return self._folder

    def before_write(self, path: Path, root: Path) -> None:
        """Keep a copy of the file as it is, unless an earlier save of this session already holds its original."""
        if not path.is_relative_to(root) or not path.exists():
            return
        edit = self._edits.get(_key(path))
        if edit is not None and self._is_own(edit):
            return
        self._edits.pop(_key(path), None)
        if self._folder is None:
            self._folder = get_data_dir() / _FOLDER_NAME
            shutil.rmtree(self._folder, ignore_errors=True)  # what a session that did not end properly left
        self._copies += 1
        backup = backup_file(path, root, self._folder / str(self._copies))
        self._edits[_key(path)] = SessionEdit(path, path, root, backup, ("", ""), file_stamp(path))

    def after_write(self, path: Path, poem: PoemDocument) -> None:
        """Remember what was written, to tell it from what another program writes later."""
        if edit := self._edits.get(_key(path)):
            edit.written = (poem.title, poem.body)
            edit.stamp = file_stamp(path)

    def moved(self, moves: list[tuple[Path, Path]]) -> None:
        """Follow renamed and moved files."""
        edits = list(self._edits.values())
        self._edits = {}
        for edit in edits:
            edit.path = moved_path(edit.path, moves)
            self._edits[_key(edit.path)] = edit

    def changes(self) -> list[FileChange]:
        """The files edited by hand and still as this program left them, as changes with the original poem."""
        found = []
        for key, edit in list(self._edits.items()):
            if not edit.path.exists() or not self._is_own(edit):
                del self._edits[key]
                continue
            found.append(
                FileChange(
                    edit.first_path, edit.path, read_poem(edit.backup), edit.backup, False, False, edit.root, True
                )
            )
        return found

    def clear(self) -> None:
        """Forget every edit and remove the copies."""
        self._edits.clear()
        if self._folder is not None:
            shutil.rmtree(self._folder, ignore_errors=True)
            self._folder = None

    @staticmethod
    def _is_own(edit: SessionEdit) -> bool:
        """True when the file holds what this program wrote last; the file is read only when it was touched."""
        stamp = file_stamp(edit.path)
        if stamp == edit.stamp:
            return True
        try:
            poem = read_poem(edit.path)
        except Exception:  # not readable now: it is looked at again the next time
            return True
        if (poem.title, poem.body) != edit.written:
            return False
        edit.stamp = stamp  # written again with the same words, as new margins are
        return True


session_edits = SessionEdits()
