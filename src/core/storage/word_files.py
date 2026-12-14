"""The words the user added to the dictionary, kept in the library folder so that they travel with the poems.

Each computer writes a file of its own, so a sync program never meets two writers of one file; the words of the
library are those of all the files.
"""

import json
import platform
from pathlib import Path

from helpers.files import file_stamp, replacing, safe_filename

_WORDS_FOLDER = ".words"  # hidden: neither the tree nor the index looks into it
_WORDS_KEY = "words"


def words_stamps(root: Path) -> dict[Path, tuple[int, int] | None]:
    """Return every word file of the library with its time and size, to see later whether one was written again."""
    return {path: file_stamp(path) for path in (root / _WORDS_FOLDER).glob("*.json")}


def read_words(root: Path) -> set[str]:
    """Return the added words of the library."""
    return set().union(*(_words_of(path) for path in words_stamps(root)))


def write_words(root: Path, words: set[str]) -> None:
    """Add words to the file of this computer."""
    path = root / _WORDS_FOLDER / f"{safe_filename(platform.node(), 'computer')}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    known = _words_of(path)
    if words <= known:
        return
    with replacing(path) as temporary:
        text = json.dumps({_WORDS_KEY: sorted(known | words)}, ensure_ascii=False, indent=2)
        temporary.write_text(text, encoding="utf-8")


def _words_of(path: Path) -> set[str]:
    try:
        stored = json.loads(path.read_text(encoding="utf-8-sig"))  # an editor may have added a byte order mark
        return set(stored[_WORDS_KEY])
    except (OSError, ValueError, KeyError, TypeError):
        return set()
