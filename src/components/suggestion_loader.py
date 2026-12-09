"""Loads the suggestions of a word in the background, so a menu or a pane can open at once."""

from collections.abc import Callable

from PyQt6.QtCore import QObject

from core.text.spelling import spell_checker
from core.workers.call_worker import CallWorker


class SuggestionLoader(QObject):
    """Asks for the suggestions of one word at a time; an answer for an earlier word is dropped."""

    def __init__(self, parent: QObject):
        super().__init__(parent)
        self._word = ""
        self._workers: list[CallWorker] = []  # kept until they finish

    def load(self, word: str, on_ready: Callable[[list[str], bool], None]) -> None:
        """Call on_ready(found, last) with the quick suggestions, then with those of the dictionary (last is True).

        Both searches are slow for some words, so neither runs in the thread of the window.
        """
        self._word = word
        self._ask(word, spell_checker.quick_suggestions, lambda found: self._on_quick(word, found, on_ready))

    def cancel(self) -> None:
        """Drop the answer that is still coming."""
        self._word = ""

    def _on_quick(self, word: str, found: list[str], on_ready: Callable[[list[str], bool], None]) -> None:
        on_ready(found, False)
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
