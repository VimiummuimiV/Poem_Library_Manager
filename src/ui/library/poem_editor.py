"""The poem editor: title, text, autosave, file name that follows the title, script conversion."""
from datetime import datetime
from pathlib import Path

from PyQt6.QtCore import QTimer, pyqtSignal
from PyQt6.QtGui import QKeySequence, QShortcut, QTextCursor
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QMessageBox, QToolButton, QVBoxLayout, QWidget

from components.icon_button import IconButton
from core.storage.docx_files import PoemDocument, read_poem_document, write_poem_document
from core.storage.library_files import rename_entry
from core.text.poem_text import detect_language, display_title, file_stem
from core.text.transliteration import cyrillic_to_latin, latin_to_cyrillic
from settings.config import config
from ui.library.diacritic_inputs import DiacriticLineEdit, DiacriticTextEdit

_AUTOSAVE_DELAY_MS = 2000
_NO_DOCUMENT_HINT = "Выбери стихотворение в дереве слева"
_BODY_HINT = "Текст стихотворения. Диакритика: поставь курсор после буквы a, i, s или t и нажми ` (клавиша слева от 1)"
_TITLE_HINT = "Заголовок (если пусто, файл называется по первой строке)"
_SCRIPT_TOOLTIP = "Сменить письмо: кириллица ⇄ латиница (выделенный фрагмент или весь текст)"


class PoemEditor(QWidget):
    """Edits one poem file; saves by itself and names the file after the title."""

    saved = pyqtSignal(object, object)
    renamed = pyqtSignal(object, object)
    duplicate_jump_requested = pyqtSignal()
    status_message = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._path: Path | None = None
        self._dirty = False
        self._name_stale = False
        self._loading = False

        self._title_edit = DiacriticLineEdit()
        self._title_edit.setPlaceholderText(_TITLE_HINT)
        self._body_edit = DiacriticTextEdit()
        self._duplicate_badge = QToolButton()
        self._duplicate_badge.setObjectName("duplicateBadge")
        self._duplicate_badge.hide()
        self._script_button = IconButton("line/translate-2-line.svg", _SCRIPT_TOOLTIP)
        self._sync_button = IconButton("line/link-m-line.svg", "", checkable=True)
        self._autosave_button = IconButton("line/timer-line.svg", "", checkable=True)
        self._save_button = IconButton("line/save-line.svg", "Сохранить (Ctrl+S)")
        self._state_label = QLabel()
        self._state_label.setObjectName("mutedLabel")
        self._autosave_timer = QTimer(self)
        self._autosave_timer.setSingleShot(True)

        title_layout = QHBoxLayout()
        title_layout.addWidget(self._title_edit, 1)
        title_layout.addWidget(self._duplicate_badge)
        toolbar_layout = QHBoxLayout()
        for button in (self._script_button, self._sync_button, self._autosave_button, self._save_button):
            toolbar_layout.addWidget(button)
        toolbar_layout.addStretch()
        toolbar_layout.addWidget(self._state_label)
        main_layout = QVBoxLayout(self)
        main_layout.addLayout(title_layout)
        main_layout.addLayout(toolbar_layout)
        main_layout.addWidget(self._body_edit, 1)

        self._sync_button.setChecked(config.get("sync_file_name"))
        self._autosave_button.setChecked(config.get("autosave"))
        self._update_toggle_tooltips()
        self._clear()

        self._title_edit.textChanged.connect(self._on_edited)
        self._body_edit.textChanged.connect(self._on_edited)
        self._autosave_timer.timeout.connect(self._autosave)
        self._script_button.clicked.connect(self._convert_script)
        self._sync_button.toggled.connect(self._on_sync_toggled)
        self._autosave_button.toggled.connect(self._on_autosave_toggled)
        self._save_button.clicked.connect(self._save_with_rename)
        self._duplicate_badge.clicked.connect(self.duplicate_jump_requested)
        QShortcut(QKeySequence.StandardKey.Save, self, self._save_with_rename)

    @property
    def current_path(self) -> Path | None:
        """The file being edited, None when nothing is open."""
        return self._path

    def open_document(self, path: Path) -> bool:
        """Open a file; returns False when the user cancelled leaving the unsaved current one."""
        if path == self._path:
            return True
        if not self.commit():
            return False
        self._clear()
        try:
            poem = read_poem_document(path)
        except Exception as error:
            self._state_label.setText(f"Не удалось открыть: {error}")
            return True
        self._path = path
        self._set_text(poem.title, poem.body)
        self._set_editable(True)
        return True

    def commit(self) -> bool:
        """Save (or ask about) unsaved changes and sync the file name; returns False when the user cancelled."""
        if self._path is None:
            return True
        if self._dirty and not config.get("autosave"):
            answer = QMessageBox.question(
                self, "Несохранённые изменения", f"Сохранить изменения в «{self._path.stem}»?",
                QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Save,
            )
            if answer == QMessageBox.StandardButton.Discard:
                self._dirty = self._name_stale = False
                return True
            if answer != QMessageBox.StandardButton.Save:
                return False
        if self._dirty or self._name_stale:
            return self._save(rename=True)
        return True

    def go_to_line(self, number: int) -> None:
        """Select a line of the text (0 is the title) and bring it into view."""
        if number == 0:
            self._title_edit.setFocus()
            self._title_edit.selectAll()
            return
        block = self._body_edit.document().findBlockByNumber(number - 1)
        if not block.isValid():
            return
        cursor = QTextCursor(block)
        cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
        self._body_edit.setTextCursor(cursor)
        self._body_edit.centerCursor()
        self._body_edit.setFocus()

    def selected_text(self) -> str:
        """Return the selected text of the poem, empty when nothing is selected."""
        return self._body_edit.textCursor().selectedText().replace("\u2029", "\n")

    def relocate(self, old: Path, new: Path) -> None:
        """Follow the open file when it (or a folder above it) was moved or renamed."""
        if self._path == old:
            self._path = new
        elif self._path is not None and old in self._path.parents:
            self._path = new / self._path.relative_to(old)

    def close_path(self, path: Path) -> None:
        """Close the editor when the open file (or a folder above it) was deleted."""
        if self._path is not None and (self._path == path or path in self._path.parents):
            self._clear()

    def set_duplicate(self, number: int, other: Path | None) -> None:
        """Show the duplicate badge of the open poem; number 0 hides it."""
        self._duplicate_badge.setVisible(bool(number and other))
        if number and other:
            self._duplicate_badge.setText(f"№{number}")
            self._duplicate_badge.setToolTip(f"Дубликат: {other.parent.name}/{other.stem}. Нажми, чтобы перейти")

    def _clear(self) -> None:
        self._autosave_timer.stop()
        self._path = None
        self._dirty = self._name_stale = False
        self._set_text("", "")
        self._set_editable(False)
        self._duplicate_badge.hide()
        self._state_label.setText("")

    def _set_text(self, title: str, body: str) -> None:
        self._loading = True
        self._title_edit.setText(title)
        self._body_edit.setPlainText(body)
        self._loading = False

    def _set_editable(self, editable: bool) -> None:
        for widget in (self._title_edit, self._body_edit, self._script_button, self._save_button):
            widget.setEnabled(editable)
        self._body_edit.setPlaceholderText(_BODY_HINT if editable else _NO_DOCUMENT_HINT)

    def _on_edited(self) -> None:
        if self._loading or self._path is None:
            return
        self._dirty = self._name_stale = True
        self._state_label.setText("Не сохранено")
        if config.get("autosave"):
            self._autosave_timer.start(_AUTOSAVE_DELAY_MS)

    def _autosave(self) -> None:
        self._save(rename=False)

    def _save_with_rename(self) -> None:
        self._save(rename=True)

    def _save(self, *, rename: bool) -> bool:
        if self._path is None:
            return True
        self._autosave_timer.stop()
        poem = PoemDocument(self._title_edit.text(), self._body_edit.toPlainText())
        if self._dirty:
            try:
                write_poem_document(self._path, poem)
            except Exception as error:
                QMessageBox.critical(self, "Не удалось сохранить", str(error))
                return False
            self._dirty = False
            self.saved.emit(self._path, poem)
        if rename:
            self._name_stale = False
            if config.get("sync_file_name"):
                self._sync_file_name(poem)
        self._state_label.setText(f"Сохранено {datetime.now():%H:%M}")
        return True

    def _sync_file_name(self, poem: PoemDocument) -> None:
        if not display_title(poem.title, poem.body):
            return
        try:
            new_path = rename_entry(self._path, file_stem(poem.title, poem.body))
        except OSError as error:
            self.status_message.emit(f"Не удалось переименовать файл: {error}")
            return
        if new_path != self._path:
            old_path, self._path = self._path, new_path
            self.renamed.emit(old_path, new_path)
            self.status_message.emit(f"Файл переименован: {new_path.stem}")

    def _convert_script(self) -> None:
        cursor = self._body_edit.textCursor()
        selected = cursor.hasSelection()
        selection = cursor.selectedText().replace("\u2029", "\n")
        sample = selection if selected else f"{self._title_edit.text()}\n{self._body_edit.toPlainText()}"
        convert = latin_to_cyrillic if detect_language(sample) == "Latin" else cyrillic_to_latin
        cursor.beginEditBlock()
        if selected:
            cursor.insertText(convert(selection))
        else:
            self._title_edit.setText(convert(self._title_edit.text()))
            cursor.select(QTextCursor.SelectionType.Document)
            cursor.insertText(convert(self._body_edit.toPlainText()))
        cursor.endEditBlock()
        self._body_edit.setTextCursor(cursor)

    def _on_sync_toggled(self, checked: bool) -> None:
        config.set("sync_file_name", checked)
        self._update_toggle_tooltips()

    def _on_autosave_toggled(self, checked: bool) -> None:
        config.set("autosave", checked)
        self._update_toggle_tooltips()
        if checked and self._dirty:
            self._autosave_timer.start(_AUTOSAVE_DELAY_MS)
        elif not checked:
            self._autosave_timer.stop()

    def _update_toggle_tooltips(self) -> None:
        self._sync_button.setToolTip(
            f"Имя файла по заголовку: {'включено' if self._sync_button.isChecked() else 'выключено'}"
        )
        self._autosave_button.setToolTip(
            f"Автосохранение: {'включено' if self._autosave_button.isChecked() else 'выключено'}"
        )
