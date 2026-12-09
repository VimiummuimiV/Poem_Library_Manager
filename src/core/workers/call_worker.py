"""Runs one function in the background."""

from collections.abc import Callable

from PyQt6.QtCore import QThread, pyqtSignal


class CallWorker(QThread):
    """Calls a function and reports its result, or the text of its error."""

    done = pyqtSignal(object, str)

    def __init__(self, function: Callable[[], object]):
        super().__init__()
        self._function = function

    def run(self):
        """Call the function; the signal carries (result, "") or (None, error)."""
        try:
            result = self._function()
        except Exception as error:
            self.done.emit(None, str(error) or type(error).__name__)
            return
        self.done.emit(result, "")
