"""Finds poems that are the same, almost the same, share a large part, or are one inside the other, by comparing letter keys."""

from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

import numpy
from rapidfuzz import fuzz, process

MINIMUM_SIMILARITY = 0.85
# what the other poem is to the poem asked about: one is inside the other when the two differ much in length,
# else they only share a large part of their text
CONTAINS = "contains"
INSIDE = "inside"
SHARES = "shares"
_FLIPPED = {"": "", CONTAINS: INSIDE, INSIDE: CONTAINS, SHARES: SHARES}
# a shorter poem would sit inside many others by chance, so only a long one can be inside another
_MINIMUM_PART_LENGTH = 100
# the share of the long runs of letters of the shorter poem that the longer one has too: a short run is found
# in any long text by chance
_RUN_LENGTH = 10
_RUN_MULTIPLIER = numpy.uint64(1099511628211)
_MINIMUM_COVERAGE = 0.75
# poems of the same length that are not alike, yet have this share of the runs of the shorter one in common: two versions
_MINIMUM_SHARED_COVERAGE = 0.4
# a run found in more poems than this says nothing about which of them are alike
_COMMON_RUN_LIMIT = 100
# rows compared at once: the comparison can report progress and be stopped between blocks
_ROWS_PER_BLOCK = 100


class Match(NamedTuple):
    """How alike two poems are; the relation is empty for alike poems, else one is inside the other or they share a part."""

    similarity: float
    relation: str = ""


def _run_hashes(key: str) -> numpy.ndarray:
    """Return the sorted hashes of the distinct runs of letters of a key."""
    codes = numpy.frombuffer(key.encode("utf-32-le"), dtype=numpy.uint32).astype(numpy.uint64)
    hashes = numpy.zeros(max(len(codes) - _RUN_LENGTH + 1, 0), dtype=numpy.uint64)
    for offset in range(_RUN_LENGTH):
        hashes = hashes * _RUN_MULTIPLIER + codes[offset : offset + len(hashes)]
    return numpy.unique(hashes)


class DuplicateFinder:
    """Keeps for every file the other files with a similar poem; updated one file at a time or all at once."""

    def __init__(self):
        # files are numbered, so moving them never touches the comparison data
        self._numbers: dict[Path, int] = {}
        self._paths: dict[int, Path] = {}
        self._keys: dict[int, str] = {}
        self._runs: dict[int, numpy.ndarray] = {}
        self._matches: dict[int, dict[int, Match]] = {}
        # every run of every poem, sorted by the hash of the run, and the poem that has it
        self._hashes = numpy.empty(0, dtype=numpy.uint64)
        self._owners = numpy.empty(0, dtype=numpy.int64)
        self._next_number = 0

    def add(self, path: Path, key: str) -> None:
        """Compare a new or changed file with the others; an empty key matches nothing."""
        number = self._numbers.get(path)
        if number is not None and self._keys[number] == key:
            return
        number = self._register(path, key)
        self._index_runs([number])
        if key:
            self._link_similar([number], [other for other, other_key in self._keys.items() if other_key])
            self._link_related(number)

    def add_all(
        self, keys: dict[Path, str], report: Callable[[int, int], None], is_stopped: Callable[[], bool]
    ) -> bool:
        """Add many files and compare each with the others on every processor core; False when stopped."""
        if not keys:
            return True
        numbers = [self._register(path, key) for path, key in keys.items()]
        self._index_runs(numbers)
        active = [number for number in numbers if self._keys[number]]
        total = len(active) * 2
        for start in range(0, len(active), _ROWS_PER_BLOCK):
            if is_stopped():
                return False
            # the later files only: every pair is compared once
            self._link_similar(active[start : start + _ROWS_PER_BLOCK], active[start:])
            report(min(start + _ROWS_PER_BLOCK, len(active)), total)
        for index, number in enumerate(active, 1):
            if is_stopped():
                return False
            self._link_related(number)
            report(len(active) + index, total)
        return True

    def remove(self, path: Path) -> None:
        """Forget a file."""
        number = self._numbers.pop(path, None)
        if number is None:
            return
        del self._paths[number], self._keys[number]
        if len(self._runs.pop(number)):
            kept = self._owners != number
            self._hashes, self._owners = self._hashes[kept], self._owners[kept]
        for other in self._matches.pop(number):
            del self._matches[other][number]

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
        return dict(
            sorted(found, key=lambda item: (bool(item[1].relation), -item[1].similarity, str(item[0]).casefold()))
        )

    def all_matches(self) -> dict[Path, list[Path]]:
        """Return every file that has duplicates, with them."""
        return {path: list(self.matches(path)) for path, number in self._numbers.items() if self._matches[number]}

    def _register(self, path: Path, key: str) -> int:
        self.remove(path)
        number = self._next_number
        self._next_number += 1
        self._numbers[path] = number
        self._paths[number] = path
        self._keys[number] = key
        self._runs[number] = _run_hashes(key)
        self._matches[number] = {}
        return number

    def _index_runs(self, numbers: list[int]) -> None:
        """Merge the runs of the poems into the sorted index."""
        hashes = numpy.concatenate([self._runs[number] for number in numbers])
        owners = numpy.repeat(numbers, [len(self._runs[number]) for number in numbers])
        order = numpy.argsort(hashes, kind="stable")
        hashes, owners = hashes[order], owners[order]
        positions = numpy.searchsorted(self._hashes, hashes)
        self._hashes = numpy.insert(self._hashes, positions, hashes)
        self._owners = numpy.insert(self._owners, positions, owners)

    def _link(self, first: int, second: int, match: Match) -> None:
        self._matches[first][second] = match
        self._matches[second][first] = Match(match.similarity, _FLIPPED[match.relation])

    def _link_similar(self, rows: list[int], columns: list[int]) -> None:
        """Link every poem of the rows with the poems of the columns that have almost the same letters."""
        scores = process.cdist(
            [self._keys[number] for number in rows],
            [self._keys[number] for number in columns],
            scorer=fuzz.ratio,
            dtype=numpy.float64,
            score_cutoff=MINIMUM_SIMILARITY * 100,
            workers=-1,
        )
        for row, column in numpy.argwhere(scores):
            if rows[row] != columns[column]:
                self._link(rows[row], columns[column], Match(float(scores[row, column]) / 100))

    def _link_related(self, number: int) -> None:
        """Link a poem with the poems that are inside it, that it is inside, or that share a large part of it."""
        shared = self._shared_runs(self._runs[number])
        for other in numpy.flatnonzero(shared):
            if other != number and int(other) not in self._matches[number]:
                if match := self._relation(number, int(other), int(shared[other])):
                    self._link(number, int(other), match)

    def _shared_runs(self, runs: numpy.ndarray) -> numpy.ndarray:
        """Return for every poem number how many of the runs it has."""
        first = numpy.searchsorted(self._hashes, runs, "left")
        sizes = numpy.searchsorted(self._hashes, runs, "right") - first
        sizes[sizes > _COMMON_RUN_LIMIT] = 0
        offsets = numpy.cumsum(sizes) - sizes
        positions = numpy.repeat(first - offsets, sizes) + numpy.arange(sizes.sum())
        return numpy.bincount(self._owners[positions], minlength=self._next_number)

    def _relation(self, number: int, other: int, shared: int) -> Match | None:
        """The relation of the other poem to the poem, None when the two have too little in common."""
        lengths = len(self._keys[number]), len(self._keys[other])
        if min(lengths) < _MINIMUM_PART_LENGTH:
            return None
        shorter = number if lengths[0] <= lengths[1] else other
        coverage = shared / len(self._runs[shorter])
        if 2 * min(lengths) >= MINIMUM_SIMILARITY * sum(lengths):
            return Match(coverage, SHARES) if coverage >= _MINIMUM_SHARED_COVERAGE else None
        if coverage < _MINIMUM_COVERAGE:
            return None
        return Match(coverage, CONTAINS if lengths[1] > lengths[0] else INSIDE)
