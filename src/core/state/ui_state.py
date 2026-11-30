"""Remembered UI state: folders, window geometry, last page."""
from pathlib import Path

from core.state.json_state import JsonState
from helpers.data import get_data_dir

ui_state = JsonState("ui_state.json")


def get_library_root() -> Path:
    """Return the folder of exported poems (the library)."""
    return Path(ui_state.get("library_root") or get_data_dir() / "Exports")
