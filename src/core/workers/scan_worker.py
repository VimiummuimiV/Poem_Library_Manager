"""Background scan of the TXT files of a folder."""
from pathlib import Path

from PyQt6.QtCore import QThread, pyqtSignal

from core.deduplication import build_groups
from core.models import PoemOccurrence
from core.text.poem_text import LANGUAGES, detect_language, normalize_poem, read_txt, split_poems

_LANGUAGE_FOLDERS = {language.casefold() for language in LANGUAGES}
_MINIMUM_POEM_LENGTH = 20


class ScanWorker(QThread):
    """Scans a folder and emits the groups of found poems."""

    progress = pyqtSignal(int, int)
    status = pyqtSignal(str)
    scan_finished = pyqtSignal(object, object, int)

    def __init__(self, root: Path):
        super().__init__()
        self._root = root

    def run(self):
        """Read every TXT file below the root, outside the language export folders."""
        files = sorted(
            (
                path for path in self._root.rglob("*")
                if path.is_file()
                and path.suffix.lower() == ".txt"
                and not path.name.startswith("~$")
                and not any(part.casefold() in _LANGUAGE_FOLDERS for part in path.relative_to(self._root).parts[:-1])
            ),
            key=lambda path: str(path).casefold(),
        )

        poems: list[PoemOccurrence] = []
        errors: list[tuple[Path, str]] = []
        total = len(files)

        for index, path in enumerate(files, 1):
            if self.isInterruptionRequested():
                return
            try:
                self.status.emit(f"Проверка: {path.relative_to(self._root)}")
                for block_number, (heading, poem_text, *_) in enumerate(split_poems(read_txt(path)[0]), 1):
                    if len(normalize_poem(poem_text)) < _MINIMUM_POEM_LENGTH:
                        continue
                    poems.append(PoemOccurrence(path, heading, poem_text, block_number, detect_language(poem_text)))
            except Exception as error:
                errors.append((path, str(error)))
            self.progress.emit(index, total)

        self.scan_finished.emit(build_groups(poems), errors, total)
