"""The dictionary in a child process: its searches and lookups are slow pure Python, which would hold the interpreter
lock of the window in a thread. The window asks the process through `dictionary_pool`.
"""

import threading
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from core.text.spelling import SpellChecker, spell_checker
from helpers.processes import spawn_single

_checker: SpellChecker | None = None  # in the child process: its own copy of the dictionary
_pool: ProcessPoolExecutor | None = None  # in the window process
_pool_lock = threading.Lock()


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


def look_up(words: list[str]) -> dict[str, bool]:
    """Return the normalized words with whether the dictionary knows them, for `SpellChecker.learn`."""
    return _checker.known_words(words) if _checker else {}


def dictionary_pool() -> ProcessPoolExecutor | None:
    """The process with the dictionary, started when first needed; None while the dictionary is not loaded here."""
    global _pool
    with _pool_lock:
        if _pool is None and spell_checker.base_path is not None:
            _pool = spawn_single(load_dictionary, (spell_checker.base_path,))
        return _pool


def forget_pool() -> None:
    """Drop a process that cannot be used (it did not start, or broke); the next ask starts another."""
    global _pool
    with _pool_lock:
        if _pool is not None:
            _pool.shutdown(wait=False, cancel_futures=True)
            _pool = None
