"""Background load of the spelling dictionary."""

from PyQt6.QtCore import QThread, pyqtSignal

from core.text.spelling import spell_checker
from helpers.data import get_resource_dir


class DictionaryWorker(QThread):
    """Loads the Romanian dictionary so the window opens without waiting for it."""

    failed = pyqtSignal(str)

    def run(self):
        """Load the bundled dictionary."""
        try:
            spell_checker.load(get_resource_dir("dictionaries") / "ro_RO")
        except Exception as error:
            self.failed.emit(str(error))
