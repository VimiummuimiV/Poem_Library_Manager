"""Searching all poems or one text, ignoring case, diacritics and script."""

import re
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from operator import contains, eq
from pathlib import Path

from core.text.find_replace import find_matches
from core.text.similarity import search_forms

_WORD = re.compile(r"\w+")
_MAXIMUM_POEMS = 100
_MAXIMUM_LINES_PER_POEM = 5
_TITLE_LINE_NUMBER = 0
_CACHED_WORDS = 65536

# the same words are folded again and again, above all while a query is typed
_smart_forms = lru_cache(maxsize=_CACHED_WORDS)(search_forms)
# a word or a query word: its spellings, compared pair by pair
_Forms = tuple[str, ...]


@dataclass(frozen=True)
class _Word:
    start: int
    end: int
    smart: _Forms
    exact: _Forms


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
    copy_count: int = 0


@dataclass
class SearchResults:
    """The poems found (best first), how many matched in total and the library folder."""

    hits: list[SearchHit]
    total: int
    root: Path


def _fits(word: _Forms, wanted: _Forms, test: Callable[[str, str], bool]) -> bool:
    """True when the test holds for one of the spellings."""
    return any(map(test, word, wanted))


def _query_words(query: str, smart: bool) -> list[_Forms]:
    forms = (_smart_forms(word) if smart else (word.casefold(),) for word in _WORD.findall(query))
    return [wanted for wanted in forms if all(wanted)]  # a sign alone may fold to nothing


def _build_line(number: int, text: str) -> _Line:
    words = tuple(
        _Word(match.start(), match.end(), _smart_forms(match.group()), (match.group().casefold(),))
        for match in _WORD.finditer(text)
    )
    return _Line(number, text, words)


def _phrase_fits(words: tuple[_Word, ...], wanted: list[_Forms], whole_word: bool) -> bool:
    """True when neighbouring words hold the query: a phrase may begin and end inside a word."""
    if whole_word:
        tests = [eq] * len(wanted)
    elif len(wanted) == 1:
        tests = [contains]
    else:
        tests = [str.endswith, *[eq] * (len(wanted) - 2), str.startswith]
    return all(_fits(word.smart, query, test) for word, query, test in zip(words, wanted, tests))


def find_smart_matches(text: str, query: str, whole_word: bool) -> list[tuple[int, int]]:
    """Return the spans of the words that hold the query, whatever their case, diacritics and script."""
    wanted = _query_words(query, True)
    if not wanted:  # only punctuation or signs: nothing to fold
        return find_matches(text, query, False, whole_word)
    spans = []
    offset = 0
    for line in text.split("\n"):
        words = _build_line(0, line).words
        index = 0
        while index <= len(words) - len(wanted):
            group = words[index : index + len(wanted)]
            if _phrase_fits(group, wanted, whole_word):
                spans.append((offset + group[0].start, offset + group[-1].end))
                index += len(wanted)
            else:
                index += 1
        offset += len(line) + 1
    return spans


class SearchableDocument:
    """A poem prepared for searching: its title and non-empty lines with folded words."""

    def __init__(self, display_title: str, title: str, body: str):
        self.display_title = display_title
        self._lines = [_build_line(_TITLE_LINE_NUMBER, title)] if title.strip() else []
        self._lines += [_build_line(number, text) for number, text in enumerate(body.split("\n"), 1) if text.strip()]

    def search(self, path: Path, words: list[_Forms], smart: bool) -> SearchHit | None:
        """Return the hit when every query word occurs somewhere in the poem."""
        found: set[_Forms] = set()
        line_hits: list[LineHit] = []
        score = 0
        for line in self._lines:
            spans = []
            matched: set[_Forms] = set()
            for word in line.words:
                folded = word.smart if smart else word.exact
                contained = {query for query in words if _fits(folded, query, contains)}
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
        return SearchHit(
            path, self.display_title, sorted(best, key=lambda hit: hit.number), len(line_hits) - len(best), score
        )


def search_documents(documents: dict[Path, SearchableDocument], query: str, smart: bool) -> tuple[list[SearchHit], int]:
    """Search every document; returns the best poems and the total number of matching poems."""
    words = list(dict.fromkeys(_query_words(query, smart)))
    if not words:
        return [], 0
    hits = [hit for path, document in documents.items() if (hit := document.search(path, words, smart))]
    hits.sort(key=lambda hit: (-hit.score, str(hit.path).casefold()))
    return hits[:_MAXIMUM_POEMS], len(hits)
