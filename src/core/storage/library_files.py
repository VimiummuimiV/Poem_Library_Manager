"""File operations of the library: create, move, rename, list folders."""
import shutil
from pathlib import Path

from core.storage.docx_files import PoemDocument, write_poem_document
from helpers.files import safe_filename, unique_path

_NEW_FOLDER_NAME = "Новая папка"
_NEW_POEM_NAME = "Новое стихотворение"
POEM_SUFFIX = ".docx"


def _split_name(path: Path) -> tuple[str, str]:
    return (path.name, "") if path.is_dir() else (path.stem, path.suffix)


def move_entry(source: Path, target_folder: Path) -> Path:
    """Move a file or folder into target_folder and return the new path (unchanged when already there)."""
    if not target_folder.is_dir():
        raise ValueError("The target is not a folder.")
    if source == target_folder or source in target_folder.parents:
        raise ValueError("A folder cannot be moved into itself.")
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
    if new_stem.casefold() == stem.casefold():
        return path
    destination = unique_path(path.parent, new_stem, suffix)
    path.rename(destination)
    return destination


def create_folder(parent: Path) -> Path:
    """Create a new empty folder in parent."""
    folder = unique_path(parent, _NEW_FOLDER_NAME)
    folder.mkdir()
    return folder


def create_poem(parent: Path) -> Path:
    """Create a new empty poem document in parent."""
    path = unique_path(parent, _NEW_POEM_NAME, POEM_SUFFIX)
    write_poem_document(path, PoemDocument("", ""))
    return path


def list_folders(root: Path) -> list[Path]:
    """Return root and every folder below it, sorted by path."""
    return [root, *sorted((path for path in root.rglob("*") if path.is_dir()), key=lambda path: str(path).casefold())]
