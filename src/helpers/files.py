"""File name helpers shared by the export and the library."""
import re
from pathlib import Path

_FORBIDDEN_NAME_CHARACTERS = r'[<>:"/\\|?*\x00-\x1f]'
_MAXIMUM_NAME_LENGTH = 100


def safe_filename(text: str, fallback: str) -> str:
    """Return text usable as a file name on every platform."""
    name = re.sub(_FORBIDDEN_NAME_CHARACTERS, "_", text).strip(" .")
    name = re.sub(r"\s+", " ", name)
    return name[:_MAXIMUM_NAME_LENGTH].rstrip(" .") or fallback


def unique_path(folder: Path, stem: str, suffix: str = "") -> Path:
    """Return a path in folder that does not exist yet, adding (2), (3)... when needed."""
    candidate = folder / f"{stem}{suffix}"
    number = 2
    while candidate.exists():
        candidate = folder / f"{stem} ({number}){suffix}"
        number += 1
    return candidate
