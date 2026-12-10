"""Comparing duplicates in the library: opening the panel, deleting copies, swapping sides."""

from pathlib import Path

from PyQt6.QtWidgets import QMessageBox

from components.toast import ToastKind
from helpers.files import move_to_trash
from ui.dialogs.question import ask

_LISTED_FILES = 15


class LibraryCompareMixin:
    """The compare actions of LibraryPage."""

    def show_compare(self, path: Path) -> None:
        """Open a poem on the left and all its duplicates on the right."""
        if not self.editor.open_document(path):
            return
        self.show_editor()
        self.tree.show_open(path)
        copies = list(self.index.matches(path))
        if copies:
            self.editor.show_compare(copies)
            self.apply_index()

    def toggle_compare(self, path: Path | None = None) -> None:
        """Close the comparison when it is open for the poem (the one of the editor by default), open it otherwise."""
        path = path or self.editor.current_path
        if path is None:
            return
        if not self.editor.compare.isHidden() and path == self.editor.current_path:
            self.editor.close_compare()
        else:
            self.show_compare(path)

    def delete_copy(self, path: Path, confirm: bool = True) -> None:
        """Move one compared duplicate to the trash, without asking when confirm is False; the left file stays."""
        self._delete_compared("Удалить дубликат", lambda shown: [path], confirm)

    def delete_group(self, kind: str) -> None:
        """Delete the left file, every copy, or every shown poem written in one script."""

        def choose(shown: list[Path]) -> list[Path]:
            if kind == "primary":
                return shown[:1]
            # a file that only contains the left poem, or is inside it, has other text: never deleted in bulk
            parts = {path for path, match in self.index.matches(shown[0]).items() if match.relation}
            whole = [path for path in shown if path not in parts]
            if kind == "copies":
                return whole[1:]
            return [path for path in whole if self.index.language_of(path) == kind]

        self._delete_compared("Удалить дубликаты", choose)

    def promote_copy(self, path: Path) -> None:
        """Swap a duplicate with the left file."""
        if not self.editor.commit():
            return
        previous = self.editor.current_path
        # the sheets were committed, so these are the paths after a possible rename
        shown = self.editor.compare.paths()
        if path not in shown:
            return
        others = [previous if other == path else other for other in shown]
        self.editor.open_document(path)
        self.tree.select_path(path, silent=True)
        self.editor.show_compare([other for other in others if other is not None])
        self.apply_index()

    def _delete_compared(self, title: str, choose, confirm: bool = True) -> None:
        """Trash the files choose picks from the shown ones (the left one first); one always remains."""
        if not self.editor.commit() or self.editor.current_path is None:
            return
        shown = [path for path in (self.editor.current_path, *self.editor.compare.paths()) if path.exists()]
        victims = [path for path in choose(shown) if path in shown]
        remaining = [path for path in shown if path not in victims]
        if not victims:
            self.status_message.emit("Таких файлов среди сравниваемых нет", ToastKind.WARNING)
            return
        if not remaining:
            self.status_message.emit(
                "Это все копии стиха. Хотя бы одна должна остаться, поэтому ничего не удалено", ToastKind.WARNING
            )
            return
        if confirm and not self._confirm_trash(title, victims, remaining):
            return
        primary = self.editor.current_path
        trashed = 0
        for path in victims:
            if not move_to_trash(path):
                QMessageBox.critical(self, "Не удалось удалить", str(path))
                break
            self.editor.close_path(path)
            self.index.remove(path)
            trashed += 1
        if trashed:
            self.status_message.emit(f"Перемещено в корзину: {trashed}", ToastKind.SUCCESS)
        self.tree.refresh()
        if not primary.exists():
            replacement = remaining[0]
            self.editor.open_document(replacement)
            self.show_editor()
            self.tree.select_path(replacement, silent=True)
            others = [path for path in shown if path != replacement and path.exists()]
            if others:
                self.editor.show_compare(others)
        elif not self.editor.compare.paths():
            self.editor.close_compare()
        self.apply_index()

    def _confirm_trash(self, title: str, victims: list[Path], remaining: list[Path]) -> bool:
        def listed(paths: list[Path]) -> str:
            lines = [f"{path.parent.name} / {path.stem}" for path in paths[:_LISTED_FILES]]
            if len(paths) > len(lines):
                lines.append(f"… и ещё {len(paths) - len(lines)}")
            return "\n".join(lines)

        question = (
            f"Переместить в корзину ({len(victims)}):\n{listed(victims)}\n\n"
            f"Останется ({len(remaining)}):\n{listed(remaining)}"
        )
        return ask(self, title, question)
