"""A virtual sheet with one poem file: title and text, saving, and the file name that follows the title."""

import re
import shutil
from dataclasses import replace
from datetime import datetime
from pathlib import Path

from PyQt6.QtCore import QSignalBlocker, QTimer, pyqtSignal
from PyQt6.QtGui import QTextCursor
from PyQt6.QtWidgets import QApplication, QFrame, QMessageBox, QTextEdit, QVBoxLayout

from components.toast import ToastKind
from core.models import Line, PoemDocument
from core.page_format import chosen_page_mm
from core.storage.docx_layout import sheet_rules
from core.storage.library_files import NEW_POEM_NAME, rename_entry
from core.storage.library_index import moved_path
from core.storage.numbering import split_number, stem_keeping_number
from core.storage.poem_files import is_text_file, read_poem, write_poem
from core.storage.session_edits import session_edits
from core.text.poem_text import count_selected_lines, detect_language, display_title, file_stem
from helpers.files import file_stamp
from settings.config import config
from themes.theme import theme_manager
from ui.library.rich_text import load_lines, read_lines
from ui.library.sheet.sheet_disk import DiskState, SheetDiskMixin
from ui.library.sheet.sheet_header import SheetHeader
from ui.library.sheet.sheet_marks import Misspelling, SheetMarksMixin
from ui.library.sheet.sheet_paper import SheetPaper
from ui.library.sheet.sheet_text import SheetTextEdit
from ui.library.sheet.sheet_title import SheetTitleEdit

_ERROR_CHECK_DELAY_MS = 400
_PIXELS_PER_MM = 96 / 25.4
_AUTOSAVE_DELAY_MS = 2000
_COPY_NUMBER = re.compile(r" \(\d+\)$")
_TITLE_HINT = "Заголовок"
_TITLE_TOOLTIP = "Enter переименует файл по заголовку"
_DIACRITIC_HINT = "Диакритика: ` после a, i, s, t, ж; повторно: следующая форма"
_BODY_HINT = f"Текст стихотворения\n{_DIACRITIC_HINT}"
_BLANK_HINT = f"Начните писать: файл создастся сам\n{_DIACRITIC_HINT}"


def page_pixels() -> tuple[int, int]:
    """Width and height in pixels of the page size of the settings."""
    width, height = chosen_page_mm()
    return round(width * _PIXELS_PER_MM), round(height * _PIXELS_PER_MM)


class PoemSheet(SheetMarksMixin, SheetDiskMixin, QFrame):
    """Edits one poem file on pages of the size of the settings; saves by itself and names a library file after the
    title.
    """

    saved = pyqtSignal(object, object)
    renamed = pyqtSignal(object, object)
    edited = pyqtSignal()
    state_changed = pyqtSignal()
    status_message = pyqtSignal(str, object)
    focused = pyqtSignal(object)
    resized = pyqtSignal()
    errors_changed = pyqtSignal(int)
    language_changed = pyqtSignal(str)
    selection_changed = pyqtSignal()
    text_shown = pyqtSignal()
    file_requested = pyqtSignal()
    emptied = pyqtSignal()

    def __init__(self, parent=None):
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
        self._is_blank = False
        self._made_by_typing = False
        self.error_count = 0
        self.language = ""
        self._body_lines: list[Line] = []
        self.found_marks: list[QTextEdit.ExtraSelection] = []
        self.changed_marks: list[QTextEdit.ExtraSelection] = []
        self.error_mark: QTextEdit.ExtraSelection | None = None

        self.header = SheetHeader()
        self.header.hide()
        self.title_edit = SheetTitleEdit()
        self.title_edit.setObjectName("sheetTitle")
        self.title_edit.setPlaceholderText(_TITLE_HINT)
        self.title_edit.setToolTip(_TITLE_TOOLTIP)
        self.body_edit = SheetTextEdit()
        self._autosave_timer = QTimer(self)
        self._autosave_timer.setSingleShot(True)
        self.disk: DiskState | None = None
        self._error_timer = QTimer(self)
        self._error_timer.setSingleShot(True)
        self._error_timer.setInterval(_ERROR_CHECK_DELAY_MS)

        self._paper = SheetPaper(self.title_edit, self.body_edit)
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)
        main_layout.addWidget(self.header)
        main_layout.addWidget(self._paper)
        main_layout.addStretch()
        width, height = page_pixels()
        self._paper.set_page(width, height, sheet_rules())
        self.clear()

        self.title_edit.textChanged.connect(self._on_title_edited)
        theme_manager.theme_changed.connect(self._on_theme_changed)
        self.title_edit.textChanged.connect(self._on_title_changed)
        self.title_edit.returnPressed.connect(self.save_with_rename)
        self.title_edit.tab_pressed.connect(self.body_edit.setFocus)
        self.title_edit.editingFinished.connect(self._on_title_finished)
        self.body_edit.textChanged.connect(self._on_body_changed)
        self.body_edit.focused.connect(self._on_focused)
        self.body_edit.height_changed.connect(self.fit_height)
        self.body_edit.selectionChanged.connect(self.selection_changed)
        self._autosave_timer.timeout.connect(self._autosave)
        self._error_timer.timeout.connect(self.refresh_errors)
        self.title_edit.textChanged.connect(self._error_timer.start)
        self.title_edit.word_accepted.connect(self.refresh_errors)
        self.title_edit.word_accepted.connect(self._report_accepted_word)
        self.body_edit.word_accepted.connect(self._report_accepted_word)
        self.body_edit.textChanged.connect(self._error_timer.start)

    @property
    def is_plain_text(self) -> bool:
        """True for a TXT file, which has no title and keeps no formatting."""
        return self.path is not None and is_text_file(self.path)

    def load(self, path: Path) -> bool:
        """Show a file in place of the current one, which must be committed first."""
        try:
            poem = read_poem(path)
        except Exception as error:
            self.clear()
            self._set_state(f"Не удалось открыть: {error}")
            return False
        self._reset_state()
        self._set_state("")
        self.path = path
        self.remember_disk(poem)
        self._poem = poem
        is_external = not path.is_relative_to(self.root)
        self._backup_needed = is_external or poem.has_unsupported_content
        self._show_title(poem)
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
        self.refresh_errors()
        return True

    def refresh_errors(self) -> list[Misspelling]:
        """Check the text again, say so when the count or the script of the text changed, return the misspelled words."""
        self._set_language(detect_language(f"{self.title_edit.text()}\n{self.body_edit.toPlainText()}"))
        errors = self.misspellings()
        self._set_error_count(len(errors))
        self.title_edit.update()  # a word added to the dictionary or skipped loses its mark
        return errors

    def _set_error_count(self, count: int) -> None:
        if count != self.error_count:
            self.error_count = count
            self.errors_changed.emit(count)

    def _set_language(self, language: str) -> None:
        if language != self.language:
            self.language = language
            self.language_changed.emit(language)

    def show_new_title(self, title: str) -> None:
        """Show a title that was written into the file from outside; it is not an edit."""
        self._poem = replace(self._poem, title=title)
        if self.disk is not None:
            self.disk = DiskState(file_stamp(self.path), title, self.disk.body)
        with QSignalBlocker(self.title_edit):
            self.title_edit.setText(title)

    def _show_title(self, poem: PoemDocument) -> None:
        self._apply_title_font(poem)
        self.title_edit.setText(poem.title)

    def _apply_title_font(self, poem: PoemDocument) -> None:
        font = self.title_edit.font()
        font.setFamily(poem.title_font_family)
        font.setKerning(False)  # Word does not kern, and neither do the pages
        self.title_edit.setFont(font)

    def _on_title_changed(self) -> None:
        """A long title wraps on the page and takes more room."""
        self.fit_height()

    def _on_theme_changed(self) -> None:
        """A new stylesheet drops the family of the title: set it again and place the title."""
        self._apply_title_font(self._poem)
        self.fit_height()

    def clear(self) -> None:
        """Show an empty sheet."""
        self._reset_state()
        self.title_edit.clear()
        self._show_lines(self._poem)
        self._loading = False
        self.title_edit.show()
        self._set_editable(False)
        self._set_state("")
        self.fit_height()
        self._set_error_count(0)
        self._set_language("")

    def _reset_state(self) -> None:
        """Stop the previous file's timers and reset its content state before showing another one."""
        self._autosave_timer.stop()
        self.path = None
        self.disk = None
        self._is_blank = False
        self._made_by_typing = False
        self._poem = PoemDocument("")
        self._dirty = self._title_changed = False
        self._loading = True

    def show_blank(self) -> None:
        """Show an empty sheet that asks for a file of its own (`file_requested`) when the first text is typed."""
        title_had_focus = self.title_edit.hasFocus()
        self.clear()
        self._is_blank = True
        self._set_editable(True)
        self.body_edit.set_hint(_BLANK_HINT)
        if title_had_focus:  # clearing disables the title for a moment, which drops the keyboard
            self.title_edit.setFocus()

    def attach_file(self, path: Path) -> None:
        """Make a blank sheet the editor of the file just made for it; the text typed so far stays and is saved into it."""
        self.path = path
        self.remember_disk(PoemDocument(""))  # the file just made is empty
        self._is_blank = False
        self._made_by_typing = True
        self._follows_title = True
        self.body_edit.set_hint(_BODY_HINT)

    def lock_for_reading(self) -> None:
        """Stop typing into a loaded poem; the menu and the diacritic key still replace letters and words, and the file is saved."""
        self.title_edit.setReadOnly(True)
        self.body_edit.setReadOnly(True)
        self.title_edit.corrections_allowed = self.body_edit.corrections_allowed = True
        self.title_edit.setVisible(bool(self.title_edit.text()) and not is_text_file(self.path))
        self.body_edit.set_hint("")
        self.fit_height()

    def show_poem(self, poem: PoemDocument, with_title: bool) -> None:
        """Show a poem for reading only, without a file."""
        self.clear()
        self._loading = True
        self._show_title(poem)
        self._show_lines(poem)
        self._loading = False
        self.title_edit.setEnabled(True)
        self.title_edit.setReadOnly(True)
        self.title_edit.setVisible(with_title)
        self.body_edit.set_hint("")
        self.fit_height()

    def current_poem(self) -> PoemDocument:
        """Return the poem as it is on the sheet."""
        return replace(self._poem, title=self.title_edit.text(), lines=read_lines(self.body_edit))

    def print_source(self) -> Path | PoemDocument | None:
        """Save and return what to print: the DOCX file as it is, else the poem; None when saving failed."""
        if not self.commit():
            return None
        if self.path is None or is_text_file(self.path):
            return self.current_poem()
        return self.path

    @property
    def has_unsaved_changes(self) -> bool:
        """True while something typed is not in the file yet."""
        return self._dirty or self._title_changed

    def commit(self) -> bool:
        """Save unsaved changes and sync the file name; returns False when writing failed."""
        if self.path is None or not self.has_unsaved_changes:
            return True
        return self.save(rename=True)

    def save_with_rename(self) -> None:
        """Save now and name the file after the title."""
        self.save(rename=True)

    def save(self, *, rename: bool) -> bool:
        """Correct an edited title before saving; returns False when writing failed."""
        if self.path is None:
            return True
        if rename and self._title_changed:
            self.title_edit.correct_spelling()
        self._autosave_timer.stop()
        poem = self.current_poem()
        if self._dirty:
            try:
                self.keep_outside_version()
                self._create_backup()
                session_edits.before_write(self.path, self.root)
                write_poem(self.path, poem)
                self.remember_disk(poem)
                session_edits.after_write(self.path, poem)
            except Exception as error:
                QMessageBox.critical(QApplication.activeWindow(), "Не удалось сохранить", str(error))
                return False
            self._dirty = False
            self.saved.emit(self.path, poem)
            self._set_state(f"Сохранено {datetime.now():%H:%M}")
        if rename:
            self._sync_file_name(poem)
        return True

    def relocate(self, moves: list[tuple[Path, Path]]) -> None:
        """Follow the open file when it (or a folder above it) was moved or renamed."""
        if self.path is not None:
            self.path = moved_path(self.path, moves)

    def is_unwritten(self) -> bool:
        """True when the file was made for this sheet by typing and the title and the text are empty again."""
        return self._made_by_typing and not self.title_edit.text() and self.body_edit.document().isEmpty()

    def is_inside(self, path: Path) -> bool:
        """True when the open file is path or lies below it."""
        return self.path is not None and self.path.is_relative_to(path)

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

    def cursor_state(self) -> tuple[int, bool]:
        """The place of the text cursor and whether the text has the keyboard."""
        return self.body_edit.textCursor().position(), self.body_edit.hasFocus()

    def restore_cursor(self, position: int) -> None:
        """Put the text cursor back at a place of the text."""
        cursor = self.body_edit.textCursor()
        cursor.setPosition(min(position, self.body_edit.document().characterCount() - 1))
        self.body_edit.setTextCursor(cursor)

    def focus_text(self) -> None:
        """Give the keyboard to the text."""
        self.body_edit.setFocus()

    def selected_text(self) -> str:
        """Return the selected text of the poem, empty when nothing is selected."""
        return self.body_edit.textCursor().selectedText().replace("\u2029", "\n")

    def selected_line_counts(self) -> tuple[int, int]:
        """Return the lines the selection spans and how many of them are not empty."""
        return count_selected_lines(self.selected_text())

    def apply_page_setup(self) -> None:
        """Lay the sheet out on pages of the size and with the margins of the settings."""
        width, height = page_pixels()
        self._paper.set_page(width, height, sheet_rules())
        self.fit_height()

    def set_columns(self, columns: int) -> None:
        """Put this many pages in a row."""
        self._paper.set_columns(columns)

    def fit_height(self) -> None:
        """Make the sheet as big as its pages, at least one."""
        self._paper.arrange()
        self.layout().activate()
        self.resize(self._paper.width(), self.layout().sizeHint().height())
        self.resized.emit()

    def _show_lines(self, poem: PoemDocument) -> None:
        with QSignalBlocker(self.body_edit):  # every inserted line would otherwise read the whole text again
            load_lines(self.body_edit, poem)
        self._body_lines = read_lines(self.body_edit)
        self.found_marks, self.changed_marks, self.error_mark = [], [], None  # they marked the previous text
        self.show_marks()
        self.text_shown.emit()

    def _set_state(self, text: str) -> None:
        self.state_text = text
        self.state_changed.emit()

    def _set_editable(self, editable: bool) -> None:
        self.title_edit.setEnabled(editable)
        self.title_edit.setReadOnly(False)
        self.body_edit.setReadOnly(not editable)
        self.body_edit.page_breaks_allowed = not self.is_plain_text
        self.title_edit.corrections_allowed = self.body_edit.corrections_allowed = False
        self.body_edit.set_hint(_BODY_HINT if editable else "")

    def _report_accepted_word(self, notice: str) -> None:
        self.status_message.emit(notice, ToastKind.SUCCESS)

    def _on_focused(self) -> None:
        self.title_edit.deselect()  # the current place is in the text now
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
        if self._title_changed:
            self.save(rename=True)

    def _on_edited(self) -> None:
        if self._loading:
            return
        if self._is_blank:
            self.file_requested.emit()  # the library makes the file and attaches it at once
        if self.path is None:
            return
        if self.is_unwritten():
            self.emptied.emit()  # the library deletes the file and shows a blank sheet
            return
        self._dirty = True
        self._set_state("Не сохранено")
        self.edited.emit()
        self._autosave_timer.start(_AUTOSAVE_DELAY_MS)

    def _autosave(self) -> None:
        self.save(rename=self._title_changed or self._follows_title)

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
            message = f"Не удалось переименовать файл: {error}"
            self.status_message.emit(message, ToastKind.ERROR)
            return
        self._follows_title = True
        if new_path.name != self.path.name:
            old_path, self.path = self.path, new_path
            session_edits.moved([(old_path, new_path)])
            self.renamed.emit(old_path, new_path)
            self.status_message.emit(f"Файл переименован: {new_path.stem}", ToastKind.INFO)
