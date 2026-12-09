"""Locations of bundled resources and persistent user data."""

import shutil
from functools import lru_cache
from pathlib import Path

from PyQt6.QtCore import QStandardPaths

_SOURCE_ROOT = Path(__file__).resolve().parents[1]
_DATA_DIRECTORY_NAME = "Poem_Library_Manager_Data"
LEGACY_DATA_DIRECTORY = Path.home() / "PoemLibrary_Data"


def get_app_dir() -> Path:
    """Return the source folder of the application: the files an update replaces."""
    return _SOURCE_ROOT


def get_resource_dir(name: str) -> Path:
    """Return a bundled resource folder (icons, ...) next to the sources."""
    return _SOURCE_ROOT / name


@lru_cache(maxsize=1)
def get_data_dir() -> Path:
    """Return the data folder in the user's documents, moving the old home folder there once."""
    documents = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation)
    path = Path(documents or Path.home() / "Documents") / _DATA_DIRECTORY_NAME
    if LEGACY_DATA_DIRECTORY.is_dir() and not path.exists():
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(LEGACY_DATA_DIRECTORY), str(path))
        except OSError:
            return LEGACY_DATA_DIRECTORY
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_state_dir() -> Path:
    """Return the folder of the JSON state files."""
    path = get_data_dir() / "data"
    path.mkdir(parents=True, exist_ok=True)
    return path
