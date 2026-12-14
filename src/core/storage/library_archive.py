"""Moving a library to another computer: one ZIP with the poem files, the folders, the recipes of the collections and
the added words.
"""

import json
import zipfile
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from core.state import collection_sources
from core.storage.collection_files import CollectionOptions, is_collection
from core.storage.library_files import list_folders, list_poems
from core.storage.word_files import read_words, write_words
from core.text.spelling import spell_checker
from helpers.files import portable_path, unique_path

_MANIFEST = "library.json"
_FILES_FOLDER = "library/"
_FORMAT_VERSION = 1
KEEP_BOTH = "keep_both"
SKIP = "skip"
REPLACE = "replace"


class ArchiveError(Exception):
    """The file is not a library archive of this program."""


def default_archive_name() -> str:
    """Return a file name for a new archive, with today's date."""
    return f"Poem_Library_Manager_{datetime.now():%Y-%m-%d}.zip"


def export_library(root: Path, target: Path) -> int:
    """Write every poem and collection below root, with the empty folders and collection recipes;
    returns the file count.
    """
    files = list_poems([root])
    if not any(not is_collection(path) for path in files):
        raise ArchiveError("В библиотеке нет стихотворений для экспорта.")
    folders = sorted(path.relative_to(root).as_posix() for path in list_folders(root)[1:])
    recipes = {}
    for path in files:
        recipe = collection_sources.recall(path) if is_collection(path) else None
        if recipe is not None:
            sources, options = recipe
            recipes[path.relative_to(root).as_posix()] = {
                "sources": [source.relative_to(root).as_posix() for source in sources if source.is_relative_to(root)],
                "options": asdict(options),
            }
    manifest = {
        "format": _FORMAT_VERSION,
        "created": datetime.now().isoformat(timespec="seconds"),
        "folders": folders,
        "collections": recipes,
        "words": sorted(read_words(root)),
    }
    with zipfile.ZipFile(target, "w", zipfile.ZIP_STORED) as archive:  # DOCX files are compressed already
        archive.writestr(_MANIFEST, json.dumps(manifest, ensure_ascii=False, indent=2))
        for path in files:
            archive.write(path, _FILES_FOLDER + path.relative_to(root).as_posix())
    return len(files)


def _manifest(archive: zipfile.ZipFile) -> dict:
    try:
        manifest = json.loads(archive.read(_MANIFEST))
    except (KeyError, ValueError) as error:
        raise ArchiveError("Это не архив библиотеки Poem Library") from error
    if manifest.get("format") != _FORMAT_VERSION:
        raise ArchiveError("Архив сделан другой версией программы")
    return manifest


def _members(archive: zipfile.ZipFile) -> list[str]:
    return [name for name in archive.namelist() if name.startswith(_FILES_FOLDER) and not name.endswith("/")]


def find_conflicts(source: Path, target: Path) -> list[Path]:
    """Return the files of the archive that already exist in the target folder."""
    with zipfile.ZipFile(source) as archive:
        _manifest(archive)
        return [
            target / name[len(_FILES_FOLDER) :]
            for name in _members(archive)
            if (target / name[len(_FILES_FOLDER) :]).exists()
        ]


def import_library(source: Path, target: Path, on_conflict: str) -> tuple[int, int]:
    """Unpack the archive into target; returns (files written, files skipped).

    on_conflict says what happens to a file that exists: SKIP, REPLACE or KEEP_BOTH (the new one gets another name).
    """
    written = skipped = 0
    renamed: dict[str, str] = {}
    root = target.resolve()
    with zipfile.ZipFile(source) as archive:
        manifest = _manifest(archive)
        for folder in manifest["folders"]:
            _safe_path(root, portable_path(folder)).mkdir(parents=True, exist_ok=True)
        for name in _members(archive):
            relative = name[len(_FILES_FOLDER) :]
            destination = _safe_path(root, relative)
            if destination.exists():
                if on_conflict == SKIP:
                    skipped += 1
                    continue
                if on_conflict == KEEP_BOTH:
                    destination = unique_path(destination.parent, destination.stem, destination.suffix)
                    renamed[relative] = destination.relative_to(root).as_posix()
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(archive.read(name))
            written += 1
    _restore_recipes(manifest["collections"], target, renamed)
    words = set(manifest.get("words", []))
    if words:
        write_words(target, words)
        spell_checker.reload_words()  # the target may be the library that is open
    return written, skipped


def _safe_path(root: Path, relative: str) -> Path:
    path = (root / relative).resolve()
    if root != path and root not in path.parents:
        raise ArchiveError(f"Недопустимый путь в архиве: {relative}")
    return path


def _restore_recipes(recipes: dict, target: Path, renamed: dict[str, str]) -> None:
    """Remember the collections again, with the paths of this computer."""
    for relative, recipe in recipes.items():
        # archives made on Windows before may hold backslashes
        relative, *sources = (portable_path(path) for path in (relative, *recipe["sources"]))
        collection_sources.remember(
            target / renamed.get(relative, relative),
            [target / renamed.get(source, source) for source in sources],
            CollectionOptions(**recipe["options"]),
        )
