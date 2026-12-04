"""Finds poems that are the same, almost the same, or one inside the other, by comparing their letter keys."""
from collections import Counter
from collections.abc import Callable
from difflib import SequenceMatcher
from pathlib import Path
from typing import NamedTuple

MINIMUM_SIMILARITY = 0.85
# what the other poem is to the poem asked about, when the two differ much in length
CONTAINS = "contains"
INSIDE = "inside"
_FLIPPED = {"": "", CONTAINS: INSIDE, INSIDE: CONTAINS}
# short pieces and a low share: poems written in the other script share few long pieces, yet still are alike
_PIECE_LENGTH = 4
_MINIMUM_SHARED_PIECES = 0.3
# a piece found in more poems than this says nothing about which of them are alike
_COMMON_PIECE_LIMIT = 100
# a shorter poem would sit inside many others by chance, so only a long one can be inside another
_MINIMUM_PART_LENGTH = 100
# the share of the long runs of letters of the shorter poem that the longer one has too: a short run is found
# in any long text by chance
_PART_RUN_LENGTH = 10
_MINIMUM_COVERAGE = 0.75
# SequenceMatcher takes time and memory by the square of the length: longer keys are compared by their pieces
_MAXIMUM_SEQUENCE_LENGTH = 6000
_MINIMUM_LONG_SIMILARITY = 0.8


class Match(NamedTuple):
    """How alike two poems are; the relation is empty for alike poems, else one is inside the other."""

    similarity: float
    relation: str = ""


def compare_keys(first: str, second: str) -> Match | None:
    """Compare two keys; None when they are unrelated. The relation says what the second poem is to the first."""
    if first == second:
        return Match(1.0)
    shorter, longer = sorted((first, second), key=len)
    if 2 * len(shorter) >= MINIMUM_SIMILARITY * (len(first) + len(second)):
        ratio = _similarity(first, second)
        return Match(ratio) if ratio >= MINIMUM_SIMILARITY else None
    if len(shorter) < _MINIMUM_PART_LENGTH:
        return None
    shorter_runs = _pieces(shorter, _PART_RUN_LENGTH)
    coverage = len(shorter_runs & _pieces(longer, _PART_RUN_LENGTH)) / len(shorter_runs)
    if coverage < _MINIMUM_COVERAGE:
        return None
    return Match(coverage, CONTAINS if len(second) > len(first) else INSIDE)


def _similarity(first: str, second: str) -> float:
    """How alike two keys of about the same length are, from 0 to 1."""
    if max(len(first), len(second)) <= _MAXIMUM_SEQUENCE_LENGTH:
        return SequenceMatcher(None, first, second, autojunk=False).ratio()
    first_pieces, second_pieces = _pieces(first), _pieces(second)
    dice = 2 * len(first_pieces & second_pieces) / (len(first_pieces) + len(second_pieces))
    return dice if dice >= _MINIMUM_LONG_SIMILARITY else 0.0


def _pieces(key: str, length: int = _PIECE_LENGTH) -> set[str]:
    return {key[start:start + length] for start in range(len(key) - length + 1)}


class DuplicateFinder:
    """Keeps for every file the other files with a similar poem; updated one file at a time."""

    def __init__(self):
        # files are numbered, so moving them never touches the comparison data
        self._numbers: dict[Path, int] = {}
        self._paths: dict[int, Path] = {}
        self._keys: dict[int, str] = {}
        self._by_key: dict[str, set[int]] = {}
        self._by_piece: dict[str, set[int]] = {}
        self._piece_counts: dict[int, int] = {}
        self._matches: dict[int, dict[int, Match]] = {}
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
        self._piece_counts[number] = len(pieces)
        shared = Counter()
        for piece in pieces:
            holders = self._by_piece.setdefault(piece, set())
            if len(holders) <= _COMMON_PIECE_LIMIT:
                shared.update(holders)
            holders.add(number)
        candidates = set(self._by_key.get(key, ()))
        # the share is of the shorter poem, so a poem inside a longer one is found whichever was added first
        candidates.update(
            other for other, count in shared.items()
            if count >= _MINIMUM_SHARED_PIECES * min(len(pieces), self._piece_counts[other])
        )
        for other in candidates:
            if match := compare_keys(key, self._keys[other]):
                self._matches[number][other] = match
                self._matches[other][number] = Match(match.similarity, _FLIPPED[match.relation])
        self._by_key.setdefault(key, set()).add(number)

    def remove(self, path: Path) -> None:
        """Forget a file."""
        number = self._numbers.pop(path, None)
        if number is None:
            return
        del self._paths[number]
        key = self._keys.pop(number)
        del self._piece_counts[number]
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

    def matches(self, path: Path) -> dict[Path, Match]:
        """Return the similar files, the most alike first and the ones that only contain or are inside last."""
        number = self._numbers.get(path)
        if number is None:
            return {}
        found = [(self._paths[other], match) for other, match in self._matches[number].items()]
        return dict(sorted(found, key=lambda item: (bool(item[1].relation), -item[1].similarity, str(item[0]).casefold())))

    def all_matches(self) -> dict[Path, list[Path]]:
        """Return every file that has duplicates, with them."""
        return {path: list(self.matches(path)) for path, number in self._numbers.items() if self._matches[number]}
