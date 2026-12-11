"""The dictionary in a child process: its searches and lookups are slow pure Python, which would hold the interpreter
lock of the window in a thread. The window asks the process through `dictionary_pool`.
"""

import threading
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from pathlib import Path

from core.text.spelling import SpellChecker, spell_checker
from helpers.processes import spawn_single

_checker: SpellChecker | None = None  # in the child process: its own copy of the dictionary
_pool: ProcessPoolExecutor | None = None  # in the window process
_pool_lock = threading.Lock()
_pool_closed = False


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
        if _pool_closed:
            return None
        if _pool is None and spell_checker.base_path is not None:
            _pool = spawn_single(load_dictionary, (spell_checker.base_path,))
        return _pool


def start_dictionary_process() -> None:
    """Start the process and its dictionary ahead of the first question, when the dictionary path is known."""
    if (pool := dictionary_pool()) is not None:
        try:
            pool.submit(is_ready)
        except (BrokenProcessPool, RuntimeError, OSError):
            forget_pool()


def forget_pool() -> None:
    """Drop a process that cannot be used (it did not start, or broke); the next ask starts another."""
    _stop_pool(wait=False)


def shutdown_dictionary_pool() -> None:
    """Stop the persistent dictionary process during application shutdown."""
    _stop_pool(wait=True, closing=True)


def _stop_pool(wait: bool, closing: bool = False) -> None:
    """Detach the current pool before shutting it down, so no caller can reuse it."""
    global _pool, _pool_closed
    with _pool_lock:
        if closing:
            _pool_closed = True
        pool, _pool = _pool, None
    if pool is not None:
        pool.shutdown(wait=wait, cancel_futures=True)
