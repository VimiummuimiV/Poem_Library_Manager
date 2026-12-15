"""One text change applied to many poem files, with a backup of every file it touches."""

import shutil
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import NamedTuple

from core.models import PoemDocument
from core.storage.library_files import rename_entry
from core.storage.poem_files import read_poem, write_poem
from helpers.data import get_data_dir


def create_backup_folder() -> Path:
    """Return a new folder for the originals of one batch change."""
    folder = get_data_dir() / "backups" / f"{datetime.now():%Y%m%d_%H%M%S_%f}"
    folder.mkdir(parents=True)
    return folder


def keep_only_backup(folder: Path) -> None:
    """Make the backup of the last change the only one: older folders of backups are removed."""
    for old in folder.parent.iterdir():
        if old != folder and old.is_dir():
            shutil.rmtree(old, ignore_errors=True)


class FileChange(NamedTuple):
    """What was done to one file: its paths, the poem written and the copy of the original."""

    old_path: Path
    new_path: Path
    poem: PoemDocument
    backup: Path
    title_changed: bool
    text_changed: bool  # the body only: the title is a change of its own
    root: Path | None = None  # the library folder of an edit made by hand; a batch change has the one of its review
    manual_only: bool = False  # edited by hand only: `poem` and `backup` are then the poem before the first edit

    @property
    def renamed(self) -> bool:
        """True when a batch change changed the file name, including a change of letter case on Windows."""
        return not self.manual_only and str(self.old_path) != str(self.new_path)


class BatchReview(NamedTuple):
    """The result of a batch change, as the review shows it."""

    title: str
    changes: list[FileChange]
    total: int
    elapsed: str
    errors: list[str]
    backup_folder: Path
    root: Path


def backup_file(path: Path, root: Path, backup_folder: Path) -> Path:
    """Copy a file into the backup folder, keeping its place below the library root."""
    target = backup_folder / (path.relative_to(root) if path.is_relative_to(root) else path.name)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(path, target)
    return target


def edit_file(
    path: Path,
    change: Callable[[PoemDocument], PoemDocument],
    rename: Callable[[str], str] | None,
    root: Path,
    backup_folder: Path,
    rewrite: bool = False,
) -> FileChange | None:
    """Change one poem, and its name with the function when given; returns what was done, None when nothing changed.

    `rewrite` writes the file in the current format even when the poem stays as it is. Collections are skipped: they
    are rebuilt from their poems.
    """
    poem = read_poem(path)
    if poem.is_collection:
        return None
    changed = change(poem)
    stem = path.stem if rename is None else rename(path.stem)
    if changed == poem and stem == path.stem and not rewrite:
        return None
    backup = backup_file(path, root, backup_folder)
    if changed != poem or rewrite:
        write_poem(path, changed)
    title_changed, text_changed = changed.title != poem.title, changed.body != poem.body
    return FileChange(path, rename_entry(path, stem), changed, backup, title_changed, text_changed)
