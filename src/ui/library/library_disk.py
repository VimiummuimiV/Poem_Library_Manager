"""Follows the library folder when another program, such as a sync program, writes into it."""

from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication, QLineEdit

from core.storage.collection_files import is_collection
from core.storage.library_files import poem_stamps
from core.storage.poem_files import read_poem
from core.text.spelling import spell_checker

# more changes at once are read by the index worker, in other processes
_MAXIMUM_READ_HERE = 10


class LibraryDiskMixin:
    """The disk side of LibraryPage, which declares index, editor, tree, disk_stamps and disk_timer."""

    def remember_disk_state(self) -> None:
        """Take the folder as it is now for the one that is shown, after the app wrote many files itself."""
        self.disk_stamps = poem_stamps(self.tree.library.root)

    def watch_disk(self) -> None:
        """Look at the folder now and then while the app is in front."""
        if QApplication.applicationState() == Qt.ApplicationState.ApplicationActive and not self._is_busy():
            self.check_disk_changes()

    def check_disk_changes(self) -> None:
        """Bring the open poems, the tree and the marks in line with the files written or removed since the last look."""
        self._follow_words()
        self._follow_open_files()
        stamps = poem_stamps(self.tree.library.root)
        known = self.disk_stamps
        if stamps == known:
            return
        self.disk_stamps = stamps
        written = [path for path, stamp in stamps.items() if known.get(path) != stamp]
        removed = [path for path in known if path not in stamps]
        self.tree.refresh()
        if len(written) > _MAXIMUM_READ_HERE:
            self.rebuild_index()
            return
        for path in removed:
            self.index.remove(path)
        for path in written:
            self._index_file(path)
        self.apply_index()

    def _is_busy(self) -> bool:
        """True while a look could disturb: an index being built, a dialog, a menu, a drag or a name being typed."""
        indexing = self.index_timer.isActive() or (self.index_worker is not None and self.index_worker.isRunning())
        focus = QApplication.focusWidget()
        renaming = isinstance(focus, QLineEdit) and self.tree.isAncestorOf(focus)
        return bool(
            indexing
            or renaming
            or QApplication.activeModalWidget()
            or QApplication.activePopupWidget()
            or QApplication.mouseButtons() != Qt.MouseButton.NoButton
        )

    def _follow_words(self) -> None:
        if spell_checker.reload_words():  # words added on another computer
            self.editor.refresh_spelling()
            self.apply_index()

    def _follow_open_files(self) -> None:
        gone = [
            sheet.path
            for sheet in self.editor.sheets()
            if sheet.path is not None and not sheet.path.exists() and not sheet.has_unsaved_changes
        ]
        for path in gone:
            self.editor.close_path(path)
        for sheet in self.editor.sheets():
            sheet.follow_disk()

    def _index_file(self, path: Path) -> None:
        if is_collection(path):
            return
        try:
            poem = read_poem(path)
        except Exception:  # not readable now: forget its stamp, so that it is read the next time
            self.disk_stamps.pop(path, None)
            return
        self.index.set_poem(path, poem)
