"""One text change applied to many poem files, with a backup of every file it touches."""
import shutil
from datetime import datetime
from pathlib import Path

from core.storage.library_files import rename_entry
from core.storage.poem_files import read_poem, write_poem
from core.text.rich_edit import EditFinder, apply_to_poem, apply_to_text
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


def edit_file(path: Path, find_edits: EditFinder, rename: bool, root: Path, backup_folder: Path) -> Path | None:
    """Change one poem (and its name when rename is set); returns its path, None when nothing changed.

    Collections are skipped: they are rebuilt from their poems.
    """
    poem = read_poem(path)
    if poem.is_collection:
        return None
    changed = apply_to_poem(poem, find_edits)
    stem = apply_to_text(path.stem, find_edits) if rename else path.stem
    if changed == poem and stem == path.stem:
        return None
    _backup(path, root, backup_folder)
    if changed != poem:
        write_poem(path, changed)
    return rename_entry(path, stem)
