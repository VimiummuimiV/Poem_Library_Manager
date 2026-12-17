"""File operations of the library: create, move, rename, list folders and poems."""

import os
import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import NamedTuple

from core.models import PoemDocument
from core.storage.poem_files import POEM_SUFFIX, write_poem
from helpers.files import safe_filename, unique_path

NEW_POEM_NAME = "Новое стихотворение"
_NEW_FOLDER_NAME = "Новая папка"


def _split_name(path: Path) -> tuple[str, str]:
    return (path.name, "") if path.is_dir() else (path.stem, path.suffix)


def is_poem_file(path: Path) -> bool:
    """True for a library poem (Word lock files are not poems)."""
    return _is_poem_name(path.name) and path.is_file()


def _visible_entries(folder: Path) -> Iterator[os.DirEntry]:
    """Every file and folder below folder; hidden ones (the service folders of sync programs) are left out."""
    try:
        with os.scandir(folder) as found:
            entries = [entry for entry in found if not entry.name.startswith(".")]
    except OSError:
        return
    for entry in entries:
        yield entry
        if entry.is_dir(follow_symlinks=False):
            yield from _visible_entries(Path(entry.path))


def _is_poem_name(name: str) -> bool:
    return name.lower().endswith(POEM_SUFFIX) and not name.startswith("~$")


class LibraryStamps(NamedTuple):
    """The library folder as it was seen: to tell later what was written again, added, removed or renamed."""

    poems: dict[Path, tuple[int, int]]  # the time and the size of every poem
    entries: frozenset[Path]  # every file and folder, so that an empty folder is seen too


def library_stamps(root: Path) -> LibraryStamps:
    """Return the poems below root with their time and size, and every file and folder there is."""
    poems, entries = {}, set()
    for entry in _visible_entries(root):
        entries.add(Path(entry.path))
        if _is_poem_name(entry.name):
            try:
                status = entry.stat()
            except OSError:  # removed while the folder was read
                continue
            poems[Path(entry.path)] = status.st_mtime_ns, status.st_size
    return LibraryStamps(poems, frozenset(entries))


def list_poems(paths: list[Path]) -> list[Path]:
    """Return the poems among the paths and everything below the folders among them."""
    poems: dict[Path, None] = {}
    for path in paths:
        candidates = sorted(Path(entry.path) for entry in _visible_entries(path)) if path.is_dir() else [path]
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
    folders = (Path(entry.path) for entry in _visible_entries(root) if entry.is_dir())
    return [root, *sorted(folders, key=lambda path: str(path).casefold())]
