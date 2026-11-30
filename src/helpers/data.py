"""Locations of bundled resources and persistent user data."""
from pathlib import Path

_SOURCE_ROOT = Path(__file__).resolve().parents[1]
_DATA_DIRECTORY_NAME = "PoemLibrary_Data"


def get_resource_dir(name: str) -> Path:
    """Return a bundled resource folder (icons, ...) next to the sources."""
    return _SOURCE_ROOT / name


def get_data_dir() -> Path:
    """Return the persistent data folder, created on first use."""
    path = Path.home() / _DATA_DIRECTORY_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_state_dir() -> Path:
    """Return the folder of the JSON state files."""
    path = get_data_dir() / "data"
    path.mkdir(parents=True, exist_ok=True)
    return path
