"""Remembered UI state: folders, window geometry, last page, zoom."""

from pathlib import Path

from core.state.json_state import JsonState
from helpers.data import LEGACY_DATA_DIRECTORY, get_data_dir

ui_state = JsonState("ui_state.json")


def get_exports_dir() -> Path:
    """Return the export folder inside the data folder."""
    return get_data_dir() / "exports"


def get_library_root() -> Path:
    """Return the folder shown in the library."""
    stored = ui_state.get("library_root")
    if not stored:
        return get_exports_dir()
    path = Path(stored)
    if not path.exists() and path.is_relative_to(LEGACY_DATA_DIRECTORY):
        return get_data_dir() / path.relative_to(LEGACY_DATA_DIRECTORY)
    return path
