"""File name helpers shared by the export and the library."""

import os
import re
import unicodedata
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path, PureWindowsPath

from PyQt6.QtCore import QFile, QUrl
from PyQt6.QtGui import QDesktopServices

_FORBIDDEN_NAME_CHARACTERS = r'[<>:"/\\|?*\x00-\x1f]'
_MAXIMUM_NAME_LENGTH = 100


@contextmanager
def replacing(path: Path) -> Iterator[Path]:
    """Yield a temporary file to write; it replaces path only when the writing succeeded."""
    temporary = path.with_name(path.name + ".tmp")
    temporary.unlink(missing_ok=True)
    try:
        yield temporary
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def file_stamp(path: Path) -> tuple[int, int] | None:
    """Return what changes when a file is written again (time and size), None when there is no file."""
    try:
        status = path.stat()
    except OSError:
        return None
    return status.st_mtime_ns, status.st_size


def open_in_default_app(path: Path) -> bool:
    """Open a file in the program the system has for it; False when the system refused."""
    return QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))


def show_in_file_manager(folder: Path) -> None:
    """Open a folder in the system file manager."""
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))


def portable_path(stored: str) -> str:
    """Return a path saved on any system with separators this one understands."""
    # only a path starting with "/" is surely not from Windows; elsewhere a backslash would become part of a name
    return stored if stored.startswith("/") else PureWindowsPath(stored).as_posix()


def safe_filename(text: str, fallback: str) -> str:
    """Return text usable as a file name on every platform."""
    name = re.sub(_FORBIDDEN_NAME_CHARACTERS, "_", text).strip(" .")
    name = re.sub(r"\s+", " ", name)
    return name[:_MAXIMUM_NAME_LENGTH].rstrip(" .") or fallback


def unique_path(folder: Path, stem: str, suffix: str = "", ignored: Path | None = None) -> Path:
    """Return a free path in folder, adding (2), (3)...; ignored is the entry being renamed."""
    candidate = folder / f"{stem}{suffix}"
    number = 2
    while candidate.exists() and not (ignored is not None and candidate.samefile(ignored)):
        candidate = folder / f"{stem} ({number}){suffix}"
        number += 1
    return candidate


def without_diacritics(text: str) -> str:
    """Return the text with the marks above and below its letters removed."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(character for character in decomposed if not unicodedata.combining(character))


def natural_key(name: str) -> tuple:
    """Sort key where 2 comes before 10, and case and diacritics do not matter."""
    parts = re.split(r"(\d+)", without_diacritics(name.casefold()))
    return tuple(int(part) if number % 2 else part for number, part in enumerate(parts)), name


def move_to_trash(path: Path) -> bool:
    """Move a file or folder to the system trash; False when the system could not."""
    # PyQt returns (success, path in the trash), so the tuple itself is always true
    trashed, _ = QFile.moveToTrash(str(path))
    return trashed
