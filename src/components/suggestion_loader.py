"""Loads the suggestions of a word in the background, so a menu or a pane can open at once."""

from collections.abc import Callable
from concurrent.futures import Future, ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from typing import ClassVar

from PyQt6.QtCore import QObject, pyqtSignal

from core.text.spelling import spell_checker
from core.text.suggestion_search import is_ready, load_dictionary, suggest
from core.workers.call_worker import CallWorker
from helpers.lifetime import run_after_delay
from helpers.processes import spawn_single

_WARM_UP_DELAY_MS = 3000  # after the window is built and the dictionary is loaded


class SuggestionLoader(QObject):
    """Asks for the suggestions of one word at a time; an answer for an earlier word is dropped.

    The quick ones take milliseconds and run in a thread. The search of the dictionary is slow pure Python (up to
    seconds on a slow processor): in a thread it would hold the interpreter lock, and the menu or pane could not paint
    until it ended, so one child process with its own copy of the dictionary does it.
    """

    _dictionary_done = pyqtSignal(str, object)  # carries the future of the search, from the thread that finishes it

    _pool: ClassVar[ProcessPoolExecutor | None] = None
    _found: ClassVar[dict[str, list[str]]] = {}  # the answers of the process, for words asked again

    def __init__(self, parent: QObject):
        super().__init__(parent)
        self._word = ""
        self._workers: list[CallWorker] = []  # kept until they finish
        self._future: Future | None = None
        self._on_ready: Callable[[list[str], bool], None] | None = None
        self._dictionary_done.connect(self._on_dictionary_done)
        run_after_delay(self, _WARM_UP_DELAY_MS, self._warm_up)

    def load(self, word: str, on_ready: Callable[[list[str], bool], None]) -> None:
        """Call on_ready(found, last) with the quick suggestions, then with those of the dictionary (last is True)."""
        self._word = word
        self._ask(word, spell_checker.quick_suggestions, lambda found: self._on_quick(word, found, on_ready))

    def cancel(self) -> None:
        """Drop the answer that is still coming."""
        self._word = ""
        if self._future is not None:
            self._future.cancel()  # only a search that has not started is stopped
            self._future = self._on_ready = None

    def _on_quick(self, word: str, found: list[str], on_ready: Callable[[list[str], bool], None]) -> None:
        on_ready(found, False)
        if word in self._found:
            on_ready(self._found[word], True)
            return
        pool = self._dictionary_pool()
        if pool is None:
            self._search_in_thread(word, on_ready)
            return
        try:
            future = pool.submit(suggest, word)
        except (BrokenProcessPool, RuntimeError, OSError):
            self._forget_pool()
            self._search_in_thread(word, on_ready)
            return
        self._future, self._on_ready = future, on_ready
        future.add_done_callback(lambda done: self._announce(word, done))

    def _announce(self, word: str, future: Future) -> None:
        """Runs in the thread of the pool, so it only passes the future on."""
        try:
            self._dictionary_done.emit(word, future)
        except RuntimeError:
            pass  # the loader is gone with its window

    def _on_dictionary_done(self, word: str, future: Future) -> None:
        if future is not self._future or future.cancelled() or word != self._word:
            return
        on_ready, self._on_ready, self._future = self._on_ready, None, None
        if future.exception() is not None:
            self._forget_pool()
            self._search_in_thread(word, on_ready)
            return
        self._found[word] = future.result()
        on_ready(self._found[word], True)

    def _search_in_thread(self, word: str, on_ready: Callable[[list[str], bool], None]) -> None:
        """Without the process (it did not start, or broke) the search runs in a thread, slow for the window."""
        self._ask(word, spell_checker.dictionary_suggestions, lambda more: on_ready(more, True))

    def _ask(self, word: str, search: Callable[[str], list[str]], on_found: Callable[[list[str]], None]) -> None:
        worker = CallWorker(lambda: search(word))
        worker.done.connect(lambda found, _error: self._on_done(word, found, on_found))
        worker.finished.connect(lambda: self._workers.remove(worker))
        self._workers.append(worker)
        worker.start()

    def _on_done(self, word: str, found: list[str] | None, on_found: Callable[[list[str]], None]) -> None:
        if word == self._word:
            on_found(found or [])

    @classmethod
    def _dictionary_pool(cls) -> ProcessPoolExecutor | None:
        """The process with the dictionary, started when first needed; None while the dictionary is not loaded."""
        if cls._pool is None and spell_checker.base_path is not None:
            cls._pool = spawn_single(load_dictionary, (spell_checker.base_path,))
        return cls._pool

    @classmethod
    def _forget_pool(cls) -> None:
        if cls._pool is not None:
            cls._pool.shutdown(wait=False, cancel_futures=True)
            cls._pool = None

    def _warm_up(self) -> None:
        """Start the process and its dictionary before the first menu asks, so the first answer is not late."""
        if (pool := self._dictionary_pool()) is not None:
            try:
                pool.submit(is_ready)
            except (BrokenProcessPool, RuntimeError, OSError):
                self._forget_pool()
