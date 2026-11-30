"""A flat JSON file in the state folder."""
import json
import os

from helpers.data import get_state_dir


class JsonState:
    """Key-value state saved to one JSON file, written only when a value changes."""

    def __init__(self, name: str, defaults: dict | None = None):
        self._path = get_state_dir() / name
        self._values = dict(defaults or {})
        try:
            stored = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if isinstance(stored, dict):
            self._values.update(stored)

    def get(self, key: str, default=None):
        """Return the stored value or the default."""
        return self._values.get(key, default)

    def set(self, key: str, value) -> None:
        """Store a value and save the file when it changed."""
        if key in self._values and self._values[key] == value:
            return
        self._values[key] = value
        temp = self._path.with_name(self._path.name + ".tmp")
        temp.write_text(json.dumps(self._values, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temp, self._path)
