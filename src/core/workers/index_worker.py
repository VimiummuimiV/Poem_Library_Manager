"""Background build of the library similarity index."""
from pathlib import Path

from PyQt6.QtCore import QThread, pyqtSignal

from core.storage.docx_files import free_parsed_documents
from core.storage.library_files import list_poems
from core.storage.library_index import IndexEntry, find_duplicates, read_entry


class IndexWorker(QThread):
    """Reads every poem file of the library and emits the index entries and their comparison."""

    progress = pyqtSignal(int, int)
    index_ready = pyqtSignal(object, object)

    def __init__(self, root: Path):
        super().__init__()
        self._root = root

    def run(self):
        """Build the index entry of every DOCX file below the root."""
        files = list_poems([self._root])
        entries: dict[Path, IndexEntry] = {}
        for index, path in enumerate(files, 1):
            if self.isInterruptionRequested():
                return
            if (entry := read_entry(path)) is not None:
                entries[path] = entry
            free_parsed_documents(index)
            self.progress.emit(index, len(files))
        self.index_ready.emit(entries, find_duplicates(entries))
