"""A virtual sheet with one poem file: title and text, saving, and the file name that follows the title."""
import re
import shutil
from dataclasses import replace
from datetime import datetime
from pathlib import Path

from PyQt6.QtCore import QTimer, pyqtSignal
from PyQt6.QtGui import QTextCursor
from PyQt6.QtWidgets import QApplication, QFrame, QHBoxLayout, QLabel, QMessageBox, QVBoxLayout

from components.elided_label import ElidedLabel
from core.models import Line, PoemDocument
from core.storage.library_files import NEW_POEM_NAME, rename_entry
from core.storage.numbering import split_number, stem_keeping_number
from core.storage.poem_files import is_text_file, read_poem, write_poem
from core.text.poem_text import display_title, file_stem
from settings.config import config
from ui.library.diacritic_inputs import DiacriticLineEdit
from ui.library.rich_text import load_lines, read_lines
from ui.library.sheet_text import SheetTextEdit

SHEET_WIDTH = 794
_SHEET_MARGINS = (64, 40, 64, 48)
_AUTOSAVE_DELAY_MS = 2000
_COPY_NUMBER = re.compile(r" \(\d+\)$")
_TITLE_HINT = "Заголовок (Enter переименует файл)"
_BODY_HINT = "Текст стихотворения. Диакритика: клавиша ` после буквы a, i, s, t или ж"
_NO_DOCUMENT_HINT = "Выбери стихотворение в дереве слева или открой файл"


class PoemSheet(QFrame):
    """Edits one poem file; saves by itself and names a library file after the title."""

    saved = pyqtSignal(object, object)
    renamed = pyqtSignal(object, object)
    edited = pyqtSignal()
    state_changed = pyqtSignal()
    status_message = pyqtSignal(str)
    focused = pyqtSignal(object)
    resized = pyqtSignal()

    def __init__(self, minimum_height: int, parent=None):
        super().__init__(parent)
        self.setObjectName("poemSheet")
        self.path: Path | None = None
        self.state_text = ""
        self.root = Path()
        self._poem = PoemDocument("")
        self._dirty = False
        self._title_changed = False
        self._follows_title = False
        self._backup_needed = False
        self._loading = False
        self._body_lines: list[Line] = []
        self._minimum_height = minimum_height

        self.header_layout = QHBoxLayout()
        self._note_label = QLabel()
        self._note_label.setObjectName("sheetNote")
        self._name_label = ElidedLabel()
        self._name_label.setObjectName("sheetNote")
        self.header_layout.addWidget(self._name_label, 1)
        self.header_layout.addWidget(self._note_label)
        self._name_label.hide()
        self.title_edit = DiacriticLineEdit()
        self.title_edit.setObjectName("sheetTitle")
        self.title_edit.setPlaceholderText(_TITLE_HINT)
        self.body_edit = SheetTextEdit()
        self._autosave_timer = QTimer(self)
        self._autosave_timer.setSingleShot(True)

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(*_SHEET_MARGINS)
        main_layout.addLayout(self.header_layout)
        main_layout.addWidget(self.title_edit)
        main_layout.addWidget(self.body_edit)
        main_layout.addStretch()
        self.clear()

        self.title_edit.textChanged.connect(self._on_title_edited)
        self.title_edit.returnPressed.connect(self.save_with_rename)
        self.title_edit.editingFinished.connect(self._on_title_finished)
        self.body_edit.textChanged.connect(self._on_body_changed)
        self.body_edit.focused.connect(self._on_focused)
        self.body_edit.height_changed.connect(self.fit_height)
        self._autosave_timer.timeout.connect(self._autosave)

    @property
    def is_plain_text(self) -> bool:
        """True for a TXT file, which has no title and keeps no formatting."""
        return self.path is not None and is_text_file(self.path)

    def show_name(self, note: str = "") -> None:
        """Show the file name (and a note) at the top of the sheet."""
        self._name_label.set_full_text(f"{self.path.parent.name} / {self.path.stem}" if self.path else "")
        self._name_label.show()
        self._note_label.setText(note)

    def load(self, path: Path) -> bool:
        """Show a file in place of the current one, which must be committed first."""
        self.clear()
        try:
            poem = read_poem(path)
        except Exception as error:
            self._set_state(f"Не удалось открыть: {error}")
            return False
        self.path = path
        self._poem = poem
        is_external = not path.is_relative_to(self.root)
        self._backup_needed = is_external or poem.has_unsupported_content
        self._loading = True
        self.title_edit.setText(poem.title)
        self._show_lines(poem)
        self._loading = False
        self.title_edit.setVisible(not is_text_file(path))
        self._follows_title = not is_external and self._is_named_after(poem)
        self._set_editable(True)
        if poem.has_unsupported_content:
            self._set_state("В файле есть таблицы или картинки: при сохранении они пропадут, копия останется в *.bak")
        elif is_external:
            self._set_state("Файл вне библиотеки: имя не меняется, перед первой записью создаётся копия *.bak")
        self.fit_height()
        return True

    def clear(self) -> None:
        """Show an empty sheet."""
        self._autosave_timer.stop()
        self.path = None
        self._poem = PoemDocument("")
        self._dirty = self._title_changed = False
        self._loading = True
        self.title_edit.clear()
        self._show_lines(self._poem)
        self._loading = False
        self.title_edit.show()
        self._set_editable(False)
        self._set_state("")
        self.fit_height()

    def show_poem(self, poem: PoemDocument, with_title: bool) -> None:
        """Show a poem for reading only, without a file."""
        self.clear()
        self._loading = True
        self.title_edit.setText(poem.title)
        self._show_lines(poem)
        self._loading = False
        self.title_edit.setEnabled(True)
        self.title_edit.setReadOnly(True)
        self.title_edit.setVisible(with_title)
        self.body_edit.setPlaceholderText("")
        self.fit_height()

    def current_poem(self) -> PoemDocument:
        """Return the poem as it is on the sheet."""
        return replace(self._poem, title=self.title_edit.text(), lines=read_lines(self.body_edit))

    def commit(self) -> bool:
        """Save (or ask about) unsaved changes and sync the file name; returns False when the user cancelled."""
        if self.path is None or not (self._dirty or self._title_changed):
            return True
        if self._dirty and not config.get("autosave"):
            answer = QMessageBox.question(
                QApplication.activeWindow(), "Несохранённые изменения", f"Сохранить изменения в «{self.path.stem}»?",
                QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Save,
            )
            if answer == QMessageBox.StandardButton.Discard:
                self._dirty = self._title_changed = False
                return True
            if answer != QMessageBox.StandardButton.Save:
                return False
        return self.save(rename=True)

    def save_with_rename(self) -> None:
        """Save now and name the file after the title."""
        self.save(rename=True)

    def save(self, *, rename: bool) -> bool:
        """Write the file when it changed; returns False when writing failed."""
        if self.path is None:
            return True
        self._autosave_timer.stop()
        poem = self.current_poem()
        if self._dirty:
            try:
                self._create_backup()
                write_poem(self.path, poem)
            except Exception as error:
                QMessageBox.critical(QApplication.activeWindow(), "Не удалось сохранить", str(error))
                return False
            self._dirty = False
            self.saved.emit(self.path, poem)
            self._set_state(f"Сохранено {datetime.now():%H:%M}")
        if rename:
            self._sync_file_name(poem)
        return True

    def save_as(self, path: Path) -> bool:
        """Write the poem to another file and continue editing that one."""
        try:
            write_poem(path, self.current_poem())
        except Exception as error:
            QMessageBox.critical(QApplication.activeWindow(), "Не удалось сохранить", str(error))
            return False
        self._dirty = self._title_changed = False
        return True

    def relocate(self, old: Path, new: Path) -> None:
        """Follow the open file when it (or a folder above it) was moved or renamed."""
        if self.path == old:
            self.path = new
        elif self.path is not None and old in self.path.parents:
            self.path = new / self.path.relative_to(old)

    def is_inside(self, path: Path) -> bool:
        """True when the open file is path or lies below it."""
        return self.path is not None and (self.path == path or path in self.path.parents)

    def go_to_line(self, number: int) -> None:
        """Select a line of the text (0 is the title)."""
        if number == 0:
            self.title_edit.setFocus()
            self.title_edit.selectAll()
            return
        block = self.body_edit.document().findBlockByNumber(number - 1)
        if not block.isValid():
            return
        cursor = QTextCursor(block)
        cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
        self.body_edit.setFocus()
        self.body_edit.setTextCursor(cursor)

    def selected_text(self) -> str:
        """Return the selected text of the poem, empty when nothing is selected."""
        return self.body_edit.textCursor().selectedText().replace("\u2029", "\n")

    def update_autosave(self) -> None:
        """Start or stop the autosave timer after the setting changed."""
        if config.get("autosave") and self._dirty:
            self._autosave_timer.start(_AUTOSAVE_DELAY_MS)
        else:
            self._autosave_timer.stop()

    def fit_height(self) -> None:
        """Make the sheet as tall as its content, at least one page."""
        self.layout().activate()
        self.resize(SHEET_WIDTH, max(self._minimum_height, self.layout().sizeHint().height()))
        self.resized.emit()

    def _show_lines(self, poem: PoemDocument) -> None:
        load_lines(self.body_edit, poem)
        self._body_lines = read_lines(self.body_edit)

    def _set_state(self, text: str) -> None:
        self.state_text = text
        self.state_changed.emit()

    def _set_editable(self, editable: bool) -> None:
        self.title_edit.setEnabled(editable)
        self.title_edit.setReadOnly(False)
        self.body_edit.setReadOnly(not editable)
        self.body_edit.setPlaceholderText(_BODY_HINT if editable else _NO_DOCUMENT_HINT)

    def _on_focused(self) -> None:
        self.focused.emit(self)

    def _on_title_edited(self) -> None:
        if not self._loading:
            self._title_changed = True
        self._on_edited()

    def _on_body_changed(self) -> None:
        # the spell checker repaints through textChanged too, so the content itself is compared
        lines = read_lines(self.body_edit)
        if lines != self._body_lines:
            self._body_lines = lines
            self._on_edited()

    def _on_title_finished(self) -> None:
        if self._title_changed and config.get("autosave"):
            self.save(rename=True)

    def _on_edited(self) -> None:
        if self._loading or self.path is None:
            return
        self._dirty = True
        self._set_state("Не сохранено")
        self.edited.emit()
        if config.get("autosave"):
            self._autosave_timer.start(_AUTOSAVE_DELAY_MS)

    def _autosave(self) -> None:
        self.save(rename=False)

    def _create_backup(self) -> None:
        if not self._backup_needed:
            return
        backup = self.path.with_name(self.path.name + ".bak")
        if not backup.exists():
            shutil.copy2(self.path, backup)
        self._backup_needed = False

    def _is_named_after(self, poem: PoemDocument) -> bool:
        """True when the file name is still automatic, so it may keep following the text."""
        stem = _COPY_NUMBER.sub("", self.path.stem)
        title_stem = file_stem(poem.title, poem.body)
        return stem == title_stem or split_number(stem)[1] in (NEW_POEM_NAME, split_number(title_stem)[1])

    def _sync_file_name(self, poem: PoemDocument) -> None:
        """A changed title always renames the file; text edits only while the name is still automatic."""
        wanted = self._title_changed or self._follows_title
        self._title_changed = False
        if not wanted or not config.get("sync_file_name") or not self.path.is_relative_to(self.root):
            return
        if self.is_plain_text or not display_title(poem.title, poem.body):
            return
        try:
            wanted_stem = stem_keeping_number(self.path, file_stem(poem.title, poem.body))
            new_path = rename_entry(self.path, wanted_stem)
        except OSError as error:
            self.status_message.emit(f"Не удалось переименовать файл: {error}")
            return
        self._follows_title = True
        if new_path.name != self.path.name:
            old_path, self.path = self.path, new_path
            self.renamed.emit(old_path, new_path)
            self.status_message.emit(f"Файл переименован: {new_path.stem}")
