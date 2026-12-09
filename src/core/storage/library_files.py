"""File operations of the library: create, move, rename, list folders and poems."""

import shutil
from pathlib import Path

from core.models import PoemDocument
from core.storage.poem_files import POEM_SUFFIX, write_poem
from helpers.files import safe_filename, unique_path

NEW_POEM_NAME = "Новое стихотворение"
_NEW_FOLDER_NAME = "Новая папка"


def _split_name(path: Path) -> tuple[str, str]:
    return (path.name, "") if path.is_dir() else (path.stem, path.suffix)


def is_poem_file(path: Path) -> bool:
    """True for a library poem (Word lock files are not poems)."""
    return path.suffix.lower() == POEM_SUFFIX and not path.name.startswith("~$") and path.is_file()


def list_poems(paths: list[Path]) -> list[Path]:
    """Return the poems among the paths and everything below the folders among them."""
    poems: dict[Path, None] = {}
    for path in paths:
        candidates = sorted(path.rglob("*")) if path.is_dir() else [path]
        poems.update(dict.fromkeys(item for item in candidates if is_poem_file(item)))
    return list(poems)


def move_entry(source: Path, target_folder: Path) -> Path:
    """Move a file or folder into target_folder and return the new path (unchanged when already there)."""
    if not target_folder.is_dir():
        raise ValueError("Это не папка.")
    if source == target_folder or source in target_folder.parents:
        raise ValueError("Папку нельзя переместить в саму себя.")
    if source.parent == target_folder:
        return source
    stem, suffix = _split_name(source)
    destination = unique_path(target_folder, stem, suffix)
    shutil.move(str(source), str(destination))
    return destination


def rename_entry(path: Path, new_stem: str) -> Path:
    """Rename a file or folder (the suffix is kept) and return the new path."""
    stem, suffix = _split_name(path)
    new_stem = safe_filename(new_stem, stem)
    if new_stem == stem:
        return path
    destination = unique_path(path.parent, new_stem, suffix, ignored=path)
    if destination.name != path.name:
        path.rename(destination)
    return destination


def create_folder(parent: Path) -> Path:
    """Create a new empty folder in parent."""
    folder = unique_path(parent, _NEW_FOLDER_NAME)
    folder.mkdir()
    return folder


def create_poem(parent: Path) -> Path:
    """Create an empty poem document in parent."""
    path = unique_path(parent, NEW_POEM_NAME, POEM_SUFFIX)
    write_poem(path, PoemDocument(""))
    return path


def list_folders(root: Path) -> list[Path]:
    """Return root and every folder below it, sorted by path."""
    return [root, *sorted((path for path in root.rglob("*") if path.is_dir()), key=lambda path: str(path).casefold())]
