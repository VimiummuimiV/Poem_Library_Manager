"""Loads the slow suggestions of the dictionary in the background, so a menu or a pane can open at once."""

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

    def load(self, word: str, on_ready: Callable[[list[str]], None]) -> None:
        """Call on_ready with the suggestions of the word when they are found (at once when they are known)."""
        self._word = word
        worker = CallWorker(lambda: spell_checker.dictionary_suggestions(word))
        worker.done.connect(lambda found, _error: self._on_done(worker, word, found, on_ready))
        worker.finished.connect(lambda: self._workers.remove(worker))
        self._workers.append(worker)
        worker.start()

    def cancel(self) -> None:
        """Drop the answer that is still coming."""
        self._word = ""

    def _on_done(self, worker: CallWorker, word: str, found: list[str] | None, on_ready) -> None:
        if word == self._word and found is not None:
            on_ready(found)
