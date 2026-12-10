"""The dictionary search for suggestions, run in a child process: it is slow pure Python, which would hold the
interpreter lock of the window in a thread.
"""

from pathlib import Path

from core.text.spelling import SpellChecker

_checker: SpellChecker | None = None


def load_dictionary(base_path: Path) -> None:
    """Load the dictionary into the child process; the pool calls it once, when the process starts."""
    global _checker
    _checker = SpellChecker()
    _checker.load(base_path)


def is_ready() -> bool:
    """True when the dictionary is loaded here; asking for it starts the process."""
    return _checker is not None


def suggest(word: str) -> list[str]:
    """Return what the dictionary suggests for a word."""
    return _checker.dictionary_suggestions(word) if _checker else []
