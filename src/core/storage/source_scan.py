"""Scanning and grouping poems from source TXT files."""
from pathlib import Path

from core.deduplication import build_groups
from core.models import PoemOccurrence
from core.text.poem_text import LANGUAGES, detect_language, normalize_poem, read_txt, split_poems

_MINIMUM_POEM_LENGTH = 20
_LANGUAGE_FOLDERS = {language.casefold() for language in LANGUAGES}


def scan_files(paths: list[Path]) -> tuple[list[PoemOccurrence], list[tuple[Path, str]]]:
    """Read and parse a batch of TXT files in a child process."""
    poems = []
    errors = []
    for path in paths:
        try:
            for block_number, (heading, poem_text, *_) in enumerate(split_poems(read_txt(path)[0]), 1):
                if len(normalize_poem(poem_text)) < _MINIMUM_POEM_LENGTH:
                    continue
                poems.append(PoemOccurrence(path, heading, poem_text, block_number, detect_language(poem_text)))
        except Exception as error:
            errors.append((path, str(error)))
    return poems, errors


def build_scan_groups(poems: list[PoemOccurrence]) -> list[list[PoemOccurrence]]:
    """Group scanned poems outside the GUI process."""
    return build_groups(poems)


def is_language_folder(name: str) -> bool:
    """Return whether a folder name is one of the generated language folders."""
    return name.casefold() in _LANGUAGE_FOLDERS
