"""One text change applied to many poem files, with a backup of every file it touches."""
import shutil
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from core.models import PoemDocument
from core.storage.library_files import rename_entry
from core.storage.poem_files import read_poem, write_poem
from helpers.data import get_data_dir


def create_backup_folder() -> Path:
    """Return a new folder for the originals of one batch change."""
    folder = get_data_dir() / "backups" / f"{datetime.now():%Y%m%d_%H%M%S_%f}"
    folder.mkdir(parents=True)
    return folder


def _backup(path: Path, root: Path, backup_folder: Path) -> None:
    target = backup_folder / (path.relative_to(root) if path.is_relative_to(root) else path.name)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(path, target)


def edit_file(
    path: Path, change: Callable[[PoemDocument], PoemDocument], rename: Callable[[str], str] | None, root: Path,
    backup_folder: Path,
) -> tuple[Path, PoemDocument] | None:
    """Change one poem, and its name with the function when given; returns its new path and the written poem.

    None when nothing changed.

    Collections are skipped: they are rebuilt from their poems.
    """
    poem = read_poem(path)
    if poem.is_collection:
        return None
    changed = change(poem)
    stem = path.stem if rename is None else rename(path.stem)
    if changed == poem and stem == path.stem:
        return None
    _backup(path, root, backup_folder)
    if changed != poem:
        write_poem(path, changed)
    return rename_entry(path, stem), changed
