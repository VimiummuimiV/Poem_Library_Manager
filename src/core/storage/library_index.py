"""The library index: similarity keys (to find the same poem written differently) and searchable text."""
from dataclasses import dataclass
from pathlib import Path

from core.storage.docx_files import PoemDocument, read_poem_document
from core.text.poem_text import display_title
from core.text.search import SearchableDocument, SearchHit, search_documents
from core.text.similarity import similarity_key


@dataclass
class IndexEntry:
    """What the index knows about one poem file."""

    key: str
    document: SearchableDocument


def make_entry(poem: PoemDocument) -> IndexEntry:
    """Build the index entry of a poem."""
    document = SearchableDocument(display_title(poem.title, poem.body), poem.title, poem.body)
    return IndexEntry(similarity_key(poem.body), document)


def read_entry(path: Path) -> IndexEntry | None:
    """Read a poem file into an index entry, None when it cannot be read."""
    try:
        return make_entry(read_poem_document(path))
    except Exception:
        return None


class LibraryIndex:
    """Index entries of the library files, the numbered groups of files with the same key, and search."""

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

    def numbers(self) -> dict[Path, int]:
        """Return the group number (from 1) of every duplicated file."""
        return {path: number for number, group in enumerate(self.groups(), 1) for path in group}

    def other_copies(self, path: Path) -> list[Path]:
        """Return the files that duplicate path, starting with the next one after it."""
        for group in self.groups():
            if path in group:
                position = group.index(path)
                return group[position + 1:] + group[:position]
        return []

    def search(self, query: str, smart: bool) -> tuple[list[SearchHit], int]:
        """Search every poem; returns the best hits and the total number of matching poems."""
        return search_documents({path: entry.document for path, entry in self._entries.items()}, query, smart)
