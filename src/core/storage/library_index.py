"""The library index: duplicates (the same poem written differently) and searchable text."""
from dataclasses import dataclass
from pathlib import Path

from core.models import PoemDocument
from core.storage.poem_files import read_poem
from core.text.duplicates import DuplicateFinder
from core.text.find_replace import find_matches
from core.text.poem_text import detect_language, display_title
from core.text.search import SearchableDocument, SearchHit, search_documents
from core.text.similarity import similarity_key


@dataclass
class IndexEntry:
    """What the index knows about one poem file."""

    key: str
    document: SearchableDocument
    title: str
    body: str
    language: str


def make_entry(poem: PoemDocument) -> IndexEntry:
    """Build the index entry of a poem."""
    body = poem.body
    document = SearchableDocument(display_title(poem.title, body), poem.title, body)
    language = detect_language(f"{poem.title}\n{body}")
    return IndexEntry(similarity_key(body), document, poem.title, body, language)


def read_entry(path: Path) -> IndexEntry | None:
    """Read a poem file into an index entry; None for a collection or a file that cannot be read."""
    try:
        poem = read_poem(path)
        return None if poem.is_collection else make_entry(poem)
    except Exception:
        return None


def moved_path(path: Path, moves: list[tuple[Path, Path]]) -> Path:
    """Return where a path is after the moves, which happen all at once."""
    for old, new in moves:
        if path == old or old in path.parents:
            return new / path.relative_to(old)
    return path


def find_duplicates(entries: dict[Path, IndexEntry]) -> DuplicateFinder:
    """Compare every entry with the others."""
    finder = DuplicateFinder()
    for path, entry in entries.items():
        finder.add(path, entry.key)
    return finder


class LibraryIndex:
    """Index entries of the library files, the groups of files with the same key, and search."""

    def __init__(self):
        self._entries: dict[Path, IndexEntry] = {}
        self._duplicates = DuplicateFinder()

    def replace(self, entries: dict[Path, IndexEntry], duplicates: DuplicateFinder) -> None:
        """Replace every entry and the comparison of them."""
        self._entries = dict(entries)
        self._duplicates = duplicates

    def set_poem(self, path: Path, poem: PoemDocument) -> None:
        """Index the new content of one file."""
        entry = self._entries[path] = make_entry(poem)
        self._duplicates.add(path, entry.key)

    def remove(self, path: Path) -> None:
        """Forget a file or everything below a folder."""
        for item in [item for item in self._entries if item == path or path in item.parents]:
            del self._entries[item]
            self._duplicates.remove(item)

    def move(self, moves: list[tuple[Path, Path]]) -> None:
        """Follow files and folders to their new paths."""
        self._entries = {moved_path(item, moves): entry for item, entry in self._entries.items()}
        self._duplicates.move(lambda path: moved_path(path, moves))

    def matches(self, path: Path) -> dict[Path, float]:
        """Return the duplicates of a file with their similarity (1 is the same text), the most alike first."""
        return self._duplicates.matches(path)

    def duplicates(self) -> dict[Path, list[Path]]:
        """Return every file that has duplicates, with them."""
        return self._duplicates.all_matches()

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
