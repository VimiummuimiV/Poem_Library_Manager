"""Searching poems line by line, ignoring case, diacritics and script."""
import re
from dataclasses import dataclass
from pathlib import Path

from core.text.similarity import fold_text

_WORD = re.compile(r"\w+")
_MAXIMUM_POEMS = 100
_MAXIMUM_LINES_PER_POEM = 5
_TITLE_LINE_NUMBER = 0


@dataclass(frozen=True)
class _Word:
    start: int
    end: int
    smart: str
    exact: str


@dataclass(frozen=True)
class _Line:
    number: int
    text: str
    words: tuple[_Word, ...]


@dataclass
class LineHit:
    """A matching line: its number in the poem (0 is the title), its text and what to highlight."""

    number: int
    text: str
    spans: list[tuple[int, int]]
    matched: int


@dataclass
class SearchHit:
    """A poem that matches: the best matching lines and how many more there are."""

    path: Path
    title: str
    lines: list[LineHit]
    hidden_lines: int
    score: int
    duplicate_number: int = 0


@dataclass
class SearchResults:
    """The poems found (best first), how many matched in total and the library folder."""

    hits: list[SearchHit]
    total: int
    root: Path


def _build_line(number: int, text: str) -> _Line:
    words = tuple(
        _Word(match.start(), match.end(), fold_text(match.group()), match.group().casefold())
        for match in _WORD.finditer(text)
    )
    return _Line(number, text, words)


class SearchableDocument:
    """A poem prepared for searching: its title and non-empty lines with folded words."""

    def __init__(self, display_title: str, title: str, body: str):
        self.display_title = display_title
        self._lines = [_build_line(_TITLE_LINE_NUMBER, title)] if title.strip() else []
        self._lines += [_build_line(number, text) for number, text in enumerate(body.split("\n"), 1) if text.strip()]

    def search(self, path: Path, words: list[str], smart: bool) -> SearchHit | None:
        """Return the hit when every query word occurs somewhere in the poem."""
        found: set[str] = set()
        line_hits: list[LineHit] = []
        score = 0
        for line in self._lines:
            spans = []
            matched: set[str] = set()
            for word in line.words:
                folded = word.smart if smart else word.exact
                contained = {query for query in words if query in folded}
                if contained:
                    spans.append((word.start, word.end))
                    matched |= contained
            if matched:
                found |= matched
                line_hits.append(LineHit(line.number, line.text, spans, len(matched)))
                score += len(matched) ** 2 + (5 if line.number == _TITLE_LINE_NUMBER else 0)
        if found != set(words):
            return None
        best = sorted(line_hits, key=lambda hit: (-hit.matched, hit.number))[:_MAXIMUM_LINES_PER_POEM]
        return SearchHit(path, self.display_title, sorted(best, key=lambda hit: hit.number), len(line_hits) - len(best), score)


def search_documents(documents: dict[Path, SearchableDocument], query: str, smart: bool) -> tuple[list[SearchHit], int]:
    """Search every document; returns the best poems and the total number of matching poems."""
    words = list(dict.fromkeys(fold_text(word) if smart else word.casefold() for word in _WORD.findall(query)))
    if not words:
        return [], 0
    hits = [hit for path, document in documents.items() if (hit := document.search(path, words, smart))]
    hits.sort(key=lambda hit: (-hit.score, str(hit.path).casefold()))
    return hits[:_MAXIMUM_POEMS], len(hits)
