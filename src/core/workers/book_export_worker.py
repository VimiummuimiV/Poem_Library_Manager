"""Background export of a collection: every format is written by its own process."""
import os
from concurrent.futures import ProcessPoolExecutor, as_completed
from multiprocessing import get_context
from pathlib import Path

from PyQt6.QtCore import QThread, pyqtSignal

from core.storage.book_export.export_book import export_format, target_path
from core.storage.book_export.export_options import FORMATS, ExportOptions
from core.storage.collection_files import read_collection

_LABELS = {export_format_info.key: export_format_info.label for export_format_info in FORMATS}


class BookExportWorker(QThread):
    """Reads the collection once and writes the chosen formats; `written` and `errors` tell the result."""

    progress = pyqtSignal(int)

    def __init__(self, collection: Path, title: str, folder: Path, keys: list[str], options: ExportOptions):
        super().__init__()
        self._collection = collection
        self._title = title
        self._folder = folder
        self._keys = keys
        self._options = options
        self.written: list[Path] = []
        self.errors: list[str] = []

    def run(self):
        """Pure Python layout work stays out of this process, so the window never freezes."""
        try:
            poems = read_collection(self._collection)
        except Exception as error:
            self.errors.append(str(error))
            return
        workers = min(len(self._keys), os.cpu_count() or 1)
        with ProcessPoolExecutor(max_workers=workers, mp_context=get_context("spawn")) as pool:
            futures = {
                pool.submit(
                    export_format, key, poems, self._title, target_path(self._folder, self._collection.stem, key), self._options
                ): key
                for key in self._keys
            }
            for done, future in enumerate(as_completed(futures), 1):
                try:
                    self.written.append(Path(future.result()))
                except Exception as error:
                    self.errors.append(f"{_LABELS[futures[future]]}: {error}")
                self.progress.emit(done)
