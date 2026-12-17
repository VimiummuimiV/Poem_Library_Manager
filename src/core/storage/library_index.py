"""The library index: duplicates (the same poem written differently) and searchable text."""

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from core.models import PoemDocument
from core.storage.docx_files import free_parsed_documents
from core.storage.poem_files import read_poem
from core.text.duplicates import DuplicateFinder, Match
from core.text.find_replace import find_matches
from core.text.poem_text import detect_language, display_title
from core.text.search import SearchableDocument, SearchHit, search_documents
from core.text.similarity import similarity_key
from core.text.spelling import WORD_PATTERN, spell_checker

_SPELLING_PROGRESS_INTERVAL = 100


@dataclass
class IndexEntry:
    """What the index knows about one poem file."""

    key: str
    document: SearchableDocument
    title: str
    body: str
    language: str
    words: Counter[str]
    misspelled: dict[str, int] = field(
        default_factory=dict
    )  # the words the dictionary does not know, with their counts


def make_entry(poem: PoemDocument) -> IndexEntry:
    """Build the index entry of a poem."""
    body = poem.body
    document = SearchableDocument(display_title(poem.title, body), poem.title, body)
    language = detect_language(f"{poem.title}\n{body}")
    words = Counter(match.group() for match in WORD_PATTERN.finditer(f"{poem.title}\n{body}"))
    return IndexEntry(similarity_key(body), document, poem.title, body, language, words)


def read_entry(path: Path) -> IndexEntry | None:
    """Read a poem file into an index entry; None for a collection or a file that cannot be read."""
    try:
        poem = read_poem(path)
        return None if poem.is_collection else make_entry(poem)
    except Exception:
        return None


def read_entries(paths: list[Path]) -> dict[Path, IndexEntry]:
    """Read poem files into index entries: the work of one process of the pool that builds the index."""
    entries = {}
    for count, path in enumerate(paths, 1):
        if (entry := read_entry(path)) is not None:
            entries[path] = entry
        free_parsed_documents(count)
    return entries


def check_spelling(entries: Iterable[IndexEntry], report=None, is_stopped=None) -> bool:
    """Find unknown words once and report progress; False when the caller stops the check."""
    entries = list(entries)
    words = set().union(*(entry.words for entry in entries)) if entries else set()
    unknown = set()
    for index, word in enumerate(words, 1):
        if is_stopped is not None and is_stopped():
            return False
        if spell_checker.is_unknown(word):
            unknown.add(word)
        if report is not None and (index % _SPELLING_PROGRESS_INTERVAL == 0 or index == len(words)):
            report(index, len(words))
    for entry in entries:
        entry.misspelled = {word: count for word, count in entry.words.items() if word in unknown}
    return True


def moved_path(path: Path, moves: list[tuple[Path, Path]]) -> Path:
    """Return where a path is after the moves, which happen all at once."""
    for old, new in moves:
        if path.is_relative_to(old):
            return new / path.relative_to(old)
    return path


class LibraryIndex:
    """Index entries of the library files, the groups of files with the same key, and search."""

    def __init__(self):
        self._entries: dict[Path, IndexEntry] = {}
        self._error_counts: dict[Path, int] | None = None  # counted again when the entries or accepted words change
        self._counted_for = -1
        self._duplicates = DuplicateFinder()
        self.duplicates_ready = False  # the poems are compared only when the user wants it

    def replace(self, entries: dict[Path, IndexEntry]) -> None:
        """Replace every entry; the comparison of them has to be made again."""
        self._entries = dict(entries)
        self._error_counts = None
        self.set_duplicates(None)

    def set_duplicates(self, duplicates: DuplicateFinder | None) -> None:
        """Use the comparison of every entry; None forgets it."""
        self.duplicates_ready = duplicates is not None
        self._duplicates = duplicates or DuplicateFinder()

    def has_poems(self) -> bool:
        """True when anything is indexed."""
        return bool(self._entries)

    def keys(self) -> dict[Path, str]:
        """Return the comparison key of every poem."""
        return {path: entry.key for path, entry in self._entries.items()}

    def content_of(self, path: Path) -> tuple[str, str] | None:
        """The title and the text of a file as the index knows them; None for a file it does not know."""
        entry = self._entries.get(path)
        return None if entry is None else (entry.title, entry.body)

    def set_poem(self, path: Path, poem: PoemDocument) -> None:
        """Index the new content of one file."""
        entry = self._entries[path] = make_entry(poem)
        self._error_counts = None
        check_spelling([entry])
        if self.duplicates_ready:
            self._duplicates.add(path, entry.key)

    def remove(self, path: Path) -> None:
        """Forget a file or everything below a folder."""
        for item in [item for item in self._entries if item.is_relative_to(path)]:
            del self._entries[item]
            self._duplicates.remove(item)
        self._error_counts = None

    def move(self, moves: list[tuple[Path, Path]]) -> None:
        """Follow files and folders to their new paths."""
        self._entries = {moved_path(item, moves): entry for item, entry in self._entries.items()}
        self._error_counts = None
        self._duplicates.move(lambda path: moved_path(path, moves))

    def matches(self, path: Path) -> dict[Path, Match]:
        """Return the duplicates of a file with their similarity (1 is the same text), the most alike first."""
        return self._duplicates.matches(path)

    def duplicates(self) -> dict[Path, list[Path]]:
        """Return every file that has duplicates, with them."""
        return self._duplicates.all_matches()

    def error_counts(self) -> dict[Path, int]:
        """Return how many misspelled words every poem that has some contains."""
        if self._error_counts is None or self._counted_for != spell_checker.accepted_version:
            counts = {
                path: sum(count for word, count in entry.misspelled.items() if not spell_checker.is_accepted(word))
                for path, entry in self._entries.items()
            }
            self._error_counts = {path: count for path, count in counts.items() if count}
            self._counted_for = spell_checker.accepted_version
        return dict(self._error_counts)

    def language_of(self, path: Path) -> str:
        """Return the script of an indexed poem, empty when unknown."""
        entry = self._entries.get(path)
        return entry.language if entry else ""

    def paths_in_language(self, language: str) -> list[Path]:
        """Return the poems written mostly in the script: Latin or Cyrillic."""
        return [path for path, entry in self._entries.items() if entry.language == language]

    def count_matches(self, query: str, match_case: bool, whole_word: bool) -> dict[Path, int]:
        """Return how many times query occurs in the title and text of every poem that has it."""
        counts = {}
        for path, entry in self._entries.items():
            count = sum(
                len(find_matches(line, query, match_case, whole_word))
                for line in (entry.title, *entry.body.split("\n"))
            )
            if count:
                counts[path] = count
        return counts

    def search(self, query: str, smart: bool) -> tuple[list[SearchHit], int]:
        """Search every poem; returns the best hits and the total number of matching poems."""
        return search_documents({path: entry.document for path, entry in self._entries.items()}, query, smart)
