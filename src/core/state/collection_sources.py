"""Remembers which poems every collection was compiled from, so it can be rebuilt."""
from dataclasses import asdict
from pathlib import Path

from core.state.json_state import JsonState
from core.storage.collection_files import CollectionOptions

_state = JsonState("collections.json")
_KEY = "collections"


def remember(path: Path, sources: list[Path], options: CollectionOptions) -> None:
    """Store the recipe of a collection."""
    collections = dict(_state.get(_KEY) or {})
    collections[str(path)] = {"sources": [str(source) for source in sources], "options": asdict(options)}
    _state.set(_KEY, collections)


def recall(path: Path) -> tuple[list[Path], CollectionOptions] | None:
    """Return the poems and the options of a collection, None when they are unknown."""
    recipe = (_state.get(_KEY) or {}).get(str(path))
    if recipe is None:
        return None
    return [Path(source) for source in recipe["sources"]], CollectionOptions(**recipe["options"])


def relocate(moves: list[tuple[Path, Path]]) -> None:
    """Follow poems, collections and folders that were moved or renamed, all moves at once."""

    def moved(stored: str) -> str:
        path = Path(stored)
        for old, new in moves:
            if path == old or old in path.parents:
                return str(new / path.relative_to(old))
        return stored

    collections = _state.get(_KEY) or {}
    _state.set(_KEY, {
        moved(path): {**recipe, "sources": [moved(source) for source in recipe["sources"]]}
        for path, recipe in collections.items()
    })
