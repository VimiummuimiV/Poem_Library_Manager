"""File name helpers shared by the export and the library."""
import re
import unicodedata
from pathlib import Path, PureWindowsPath

from PyQt6.QtCore import QFile, QUrl
from PyQt6.QtGui import QDesktopServices

_FORBIDDEN_NAME_CHARACTERS = r'[<>:"/\\|?*\x00-\x1f]'
_MAXIMUM_NAME_LENGTH = 100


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


def natural_key(name: str) -> tuple:
    """Sort key where 2 comes before 10, and case and diacritics do not matter."""
    folded = unicodedata.normalize("NFKD", name.casefold())
    folded = "".join(character for character in folded if not unicodedata.combining(character))
    parts = re.split(r"(\d+)", folded)
    return tuple(int(part) if number % 2 else part for number, part in enumerate(parts)), name


def move_to_trash(path: Path) -> bool:
    """Move a file or folder to the system trash; False when the system could not."""
    # PyQt returns (success, path in the trash), so the tuple itself is always true
    trashed, _ = QFile.moveToTrash(str(path))
    return trashed
