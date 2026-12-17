"""Follows the library folder when another program, such as a sync program, writes into it."""

from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication, QLineEdit

from core.storage.collection_files import is_collection
from core.storage.library_files import library_stamps
from core.storage.poem_files import read_poem
from core.storage.session_edits import session_edits
from core.text.spelling import spell_checker

# more changes at once are read by the index worker, in other processes
_MAXIMUM_READ_HERE = 10


class LibraryDiskMixin:
    """The disk side of LibraryPage, which declares index, editor, tree, disk_stamps, disk_timer, content_before and
    the signal edits_changed.
    """

    def remember_disk_state(self) -> None:
        """Take the folder as it is now for the one that is shown, after the app wrote many files itself."""
        self.disk_stamps = library_stamps(self.tree.library.root)

    def watch_disk(self) -> None:
        """Look at the folder now and then while the app is in front."""
        if QApplication.applicationState() == Qt.ApplicationState.ApplicationActive and not self._is_busy():
            self.check_disk_changes()

    def check_disk_changes(self) -> None:
        """Bring the open poems, the tree and the marks in line with the files written or removed since the last look."""
        self._follow_words()
        self._follow_open_files()
        stamps = library_stamps(self.tree.library.root)
        known = self.disk_stamps
        if stamps == known:
            return
        self.disk_stamps = stamps
        written = [path for path, stamp in stamps.poems.items() if known.poems.get(path) != stamp]
        removed = [path for path in known.poems if path not in stamps.poems]
        for path in written:
            if (content := self.index.content_of(path)) is not None:
                self.content_before[path] = content  # what the file held before the other program wrote it
        self.tree.refresh()
        if len(written) > _MAXIMUM_READ_HERE:
            self.rebuild_index()
            return
        for path in removed:
            self.index.remove(path)
        if any([self._index_file(path) for path in written]):
            self.edits_changed.emit()
        self.apply_index()

    def note_edits_from_elsewhere(self, entries: dict) -> None:
        """After the index was built again: the files another program wrote meanwhile are edits of this session."""
        if any([self._note_edit_from_elsewhere(path, entry.title, entry.body) for path, entry in entries.items()]):
            self.edits_changed.emit()
        self.content_before.clear()

    def _note_edit_from_elsewhere(self, path: Path, title: str, body: str) -> bool:
        """Tell the session edits that a file holds other words than before; True when it did."""
        before = self.content_before.pop(path, None)
        if before is None or before == (title, body):
            return False
        session_edits.record_external(path, self.tree.library.root, before)
        return True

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

    def _index_file(self, path: Path) -> bool:
        """Index a file that was written; True when it is an edit made elsewhere."""
        if is_collection(path):
            return False
        try:
            poem = read_poem(path)
        except Exception:  # not readable now: forget its stamp, so that it is read the next time
            self.disk_stamps.poems.pop(path, None)
            return False
        edited_elsewhere = self._note_edit_from_elsewhere(path, poem.title, poem.body)
        self.index.set_poem(path, poem)
        return edited_elsewhere
