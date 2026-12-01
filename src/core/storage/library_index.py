"""The library index: similarity keys (to find the same poem written differently) and searchable text."""
from dataclasses import dataclass
from pathlib import Path

from core.models import PoemDocument
from core.storage.poem_files import read_poem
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


class LibraryIndex:
    """Index entries of the library files, the groups of files with the same key, and search."""

    def __init__(self):
        self._entries: dict[Path, IndexEntry] = {}
        self._groups: list[list[Path]] | None = None

    def replace(self, entries: dict[Path, IndexEntry]) -> None:
        """Replace every entry."""
        self._entries = dict(entries)
        self._groups = None

    def set_poem(self, path: Path, poem: PoemDocument) -> None:
        """Index the new content of one file."""
        self._entries[path] = make_entry(poem)
        self._groups = None

    def remove(self, path: Path) -> None:
        """Forget a file or everything below a folder."""
        self._entries = {item: entry for item, entry in self._entries.items() if item != path and path not in item.parents}
        self._groups = None

    def move(self, old: Path, new: Path) -> None:
        """Follow a file or a folder to its new path."""
        self._entries = {
            (new / item.relative_to(old) if item == old or old in item.parents else item): entry
            for item, entry in self._entries.items()
        }
        self._groups = None

    def groups(self) -> list[list[Path]]:
        """Return the groups of two or more files with the same key, in a stable order."""
        if self._groups is None:
            by_key: dict[str, list[Path]] = {}
            for path, entry in self._entries.items():
                if entry.key:
                    by_key.setdefault(entry.key, []).append(path)
            groups = [sorted(paths, key=lambda path: str(path).casefold()) for paths in by_key.values() if len(paths) > 1]
            self._groups = sorted(groups, key=lambda paths: str(paths[0]).casefold())
        return self._groups

    def other_copies(self, path: Path) -> list[Path]:
        """Return the files that duplicate path, starting with the next one after it."""
        for group in self.groups():
            if path in group:
                position = group.index(path)
                return group[position + 1:] + group[:position]
        return []

    def is_same_poem(self, first: Path, second: Path) -> bool:
        """True while two files still hold the same poem."""
        entries = self._entries.get(first), self._entries.get(second)
        return all(entries) and entries[0].key == entries[1].key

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
