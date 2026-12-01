"""Comparing duplicates in the library: opening the panel, deleting copies, swapping sides."""
from pathlib import Path

from PyQt6.QtWidgets import QMessageBox

from helpers.files import move_to_trash


class LibraryCompareMixin:
    """The compare actions of LibraryPage."""

    def show_compare(self, path: Path) -> None:
        """Open a poem on the left and all its duplicates on the right."""
        if not self.editor.open_document(path):
            return
        self.show_editor()
        self.tree.select_path(path, silent=True)
        copies = self.index.other_copies(path)
        if copies:
            self.editor.show_compare(copies)
            self.apply_duplicates()

    def compare_open_poem(self) -> None:
        """Compare the poem of the editor."""
        if self.editor.current_path is not None:
            self.show_compare(self.editor.current_path)

    def delete_copy(self, path: Path) -> None:
        """Move one compared duplicate to the trash; the left file stays."""
        if self.editor.current_path is None or not self.editor.current_path.exists():
            return
        if not self._trash_after_question(path, self.editor.current_path):
            return
        self._forget(path)
        if not self.editor.compare.paths():
            self.editor.close_compare()

    def delete_primary(self) -> None:
        """Move the left file to the trash while at least one duplicate remains to take its place."""
        path = self.editor.current_path
        remaining = [other for other in self.editor.compare.paths() if other.exists()]
        if path is None or not remaining or not self.editor.commit():
            return
        path = self.editor.current_path
        if not self._trash_after_question(path, remaining[0]):
            return
        replacement, others = remaining[0], remaining[1:]
        self._forget(path)
        self.editor.open_document(replacement)
        self.tree.select_path(replacement, silent=True)
        if others:
            self.editor.show_compare(others)
        self.apply_duplicates()

    def promote_copy(self, path: Path) -> None:
        """Swap a duplicate with the left file."""
        if not self.editor.commit():
            return
        previous = self.editor.current_path
        # the sheet was committed, so its path is the one after a possible rename
        shown = self.editor.compare.paths()
        if path not in shown:
            return
        others = [previous if other == path else other for other in shown]
        self.editor.open_document(path)
        self.tree.select_path(path, silent=True)
        self.editor.show_compare([other for other in others if other is not None])
        self.apply_duplicates()

    def _trash_after_question(self, path: Path, kept: Path) -> bool:
        answer = QMessageBox.question(
            self, "Удалить дубликат",
            f"Переместить в корзину:\n{path.parent.name} / {path.stem}\n\n"
            f"Останется:\n{kept.parent.name} / {kept.stem}",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return False
        if not move_to_trash(path):
            QMessageBox.critical(self, "Не удалось удалить", str(path))
            return False
        return True

    def _forget(self, path: Path) -> None:
        self.editor.close_path(path)
        self.index.remove(path)
        self.tree.refresh()
        self.apply_duplicates()
