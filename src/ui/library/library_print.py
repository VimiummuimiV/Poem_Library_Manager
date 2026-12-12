"""Printing and opening in another program what is chosen in the tree."""

from pathlib import Path

from components.toast import open_with_toast
from core.storage.collection_files import is_collection
from core.storage.library_files import list_poems
from helpers.files import natural_key
from ui.dialogs.print_dialog import print_files


class LibraryPrintMixin:
    """The printing actions of the tree of LibraryPage, which declares the tree and the editor."""

    def open_externally(self, path: Path) -> None:
        """Save the open poem, then open the file in the default program."""
        if self.editor.commit():
            open_with_toast(self, path)

    def print_entries(self, paths: list[Path]) -> None:
        """Print a collection, or the poems of the selected files and folders in the order of their names."""
        if not self.editor.commit():
            return
        existing = [path for path in paths if path.exists()]
        if len(existing) != 1 or not is_collection(existing[0]):
            existing = sorted(
                (path for path in list_poems(existing) if not is_collection(path)),
                key=lambda path: [natural_key(part) for part in path.parts],
            )
        print_files(self, existing)
