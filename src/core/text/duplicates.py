"""Finds poems that are the same or almost the same by comparing their letter keys."""
from collections import Counter
from collections.abc import Callable
from difflib import SequenceMatcher
from pathlib import Path

MINIMUM_SIMILARITY = 0.85
# short pieces and a low share: poems written in the other script share few long pieces, yet still are alike
_PIECE_LENGTH = 4
_MINIMUM_SHARED_PIECES = 0.3
# a piece found in more poems than this says nothing about which of them are alike
_COMMON_PIECE_LIMIT = 100


def key_similarity(first: str, second: str) -> float:
    """Return how alike two keys are from 0 to 1; 0 below the duplicate threshold."""
    if first == second:
        return 1.0
    if 2 * min(len(first), len(second)) < MINIMUM_SIMILARITY * (len(first) + len(second)):
        return 0.0
    ratio = SequenceMatcher(None, first, second, autojunk=False).ratio()
    return ratio if ratio >= MINIMUM_SIMILARITY else 0.0


def _pieces(key: str) -> set[str]:
    return {key[start:start + _PIECE_LENGTH] for start in range(len(key) - _PIECE_LENGTH + 1)}


class DuplicateFinder:
    """Keeps for every file the other files with a similar poem; updated one file at a time."""

    def __init__(self):
        # files are numbered, so moving them never touches the comparison data
        self._numbers: dict[Path, int] = {}
        self._paths: dict[int, Path] = {}
        self._keys: dict[int, str] = {}
        self._by_key: dict[str, set[int]] = {}
        self._by_piece: dict[str, set[int]] = {}
        self._matches: dict[int, dict[int, float]] = {}
        self._next_number = 0

    def add(self, path: Path, key: str) -> None:
        """Compare a new or changed file with the others; an empty key matches nothing."""
        number = self._numbers.get(path)
        if number is not None and self._keys[number] == key:
            return
        self.remove(path)
        number = self._next_number
        self._next_number += 1
        self._numbers[path] = number
        self._paths[number] = path
        self._keys[number] = key
        self._matches[number] = {}
        if not key:
            return
        pieces = _pieces(key)
        shared = Counter()
        for piece in pieces:
            holders = self._by_piece.setdefault(piece, set())
            if len(holders) <= _COMMON_PIECE_LIMIT:
                shared.update(holders)
            holders.add(number)
        candidates = set(self._by_key.get(key, ()))
        candidates.update(
            other for other, count in shared.items() if count >= _MINIMUM_SHARED_PIECES * len(pieces)
        )
        for other in candidates:
            similarity = key_similarity(key, self._keys[other])
            if similarity:
                self._matches[number][other] = self._matches[other][number] = similarity
        self._by_key.setdefault(key, set()).add(number)

    def remove(self, path: Path) -> None:
        """Forget a file."""
        number = self._numbers.pop(path, None)
        if number is None:
            return
        del self._paths[number]
        key = self._keys.pop(number)
        for other in self._matches.pop(number):
            del self._matches[other][number]
        if not key:
            return
        self._by_key[key].discard(number)
        for piece in _pieces(key):
            self._by_piece[piece].discard(number)

    def move(self, new_path: Callable[[Path], Path]) -> None:
        """Give every file the path new_path returns for it."""
        self._numbers = {new_path(path): number for path, number in self._numbers.items()}
        self._paths = {number: path for path, number in self._numbers.items()}

    def matches(self, path: Path) -> dict[Path, float]:
        """Return the similar files with their similarity, the most alike first."""
        number = self._numbers.get(path)
        if number is None:
            return {}
        found = [(self._paths[other], similarity) for other, similarity in self._matches[number].items()]
        return dict(sorted(found, key=lambda item: (-item[1], str(item[0]).casefold())))

    def all_matches(self) -> dict[Path, list[Path]]:
        """Return every file that has duplicates, with them."""
        return {path: list(self.matches(path)) for path, number in self._numbers.items() if self._matches[number]}
