"""Exporting the library to a ZIP and importing it on another computer."""

from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication, QFileDialog, QMessageBox

from components.toast import ToastKind
from core.storage.library_archive import (
    KEEP_BOTH,
    REPLACE,
    SKIP,
    ArchiveError,
    default_archive_name,
    export_library,
    find_conflicts,
    import_library,
)

_ZIP_FILTER = "Архив библиотеки (*.zip)"
_TITLE = "Библиотека"


class LibraryArchiveMixin:
    """The export and import actions of LibraryPage."""

    def export_archive(self) -> None:
        """Save every poem and collection of the library into one ZIP."""
        if not self.index.has_poems():
            return
        if not self.editor.commit():
            return
        root = self.tree.library.root
        filename, _ = QFileDialog.getSaveFileName(
            self, "Экспорт библиотеки", str(root.parent / default_archive_name()), _ZIP_FILTER
        )
        if not filename:
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            count = export_library(root, Path(filename))
        except (ArchiveError, OSError) as error:
            QMessageBox.critical(self, _TITLE, f"Не удалось сохранить архив: {error}")
            return
        finally:
            QApplication.restoreOverrideCursor()
        self.status_message.emit(f"Экспортировано файлов: {count}", ToastKind.SUCCESS)

    def import_archive(self) -> None:
        """Unpack a library ZIP into the library folder or another one."""
        filename, _ = QFileDialog.getOpenFileName(
            self, "Импорт библиотеки", str(self.tree.library.root.parent), _ZIP_FILTER
        )
        if not filename:
            return
        target = QFileDialog.getExistingDirectory(self, "Куда распаковать", str(self.tree.library.root))
        if not target:
            return
        source, target = Path(filename), Path(target)
        try:
            conflicts = find_conflicts(source, target)
            policy = self._ask_conflict_policy(len(conflicts)) if conflicts else REPLACE
            if policy is None:
                return
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                written, skipped = import_library(source, target, policy)
            finally:
                QApplication.restoreOverrideCursor()
        except (ArchiveError, OSError) as error:
            QMessageBox.critical(self, _TITLE, f"Не удалось импортировать: {error}")
            return
        self.refresh_spelling()
        self.reload()
        self.status_message.emit(
            f"Импортировано файлов: {written}, пропущено: {skipped}. Папка: {target}", ToastKind.SUCCESS
        )

    def _ask_conflict_policy(self, count: int) -> str | None:
        box = QMessageBox(self)
        box.setWindowTitle(_TITLE)
        box.setText(f"В папке уже есть файлов с такими именами: {count}.")
        skip_button = box.addButton("Пропустить", QMessageBox.ButtonRole.AcceptRole)
        replace_button = box.addButton("Заменить", QMessageBox.ButtonRole.DestructiveRole)
        both_button = box.addButton("Оставить оба", QMessageBox.ButtonRole.AcceptRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.exec()
        return {skip_button: SKIP, replace_button: REPLACE, both_button: KEEP_BOTH}.get(box.clickedButton())
