"""The toolbar over the sheets: font, size, style, colors, alignment and text fixes."""
from functools import partial

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QTextBlockFormat, QTextCharFormat, QTextCursor
from PyQt6.QtWidgets import (
    QColorDialog, QComboBox, QDialog, QMenu, QSizePolicy, QToolBar, QToolButton,
)

from components.font_picker.font_picker_box import FontPickerBox
from components.icon_button import IconButton, load_icon
from components.scrollable_container import ScrollableContainer
from core.text.poem_text import detect_language
from core.text.punctuation import punctuation_edits
from core.text.rich_edit import apply_to_text
from core.text.title_case import change_case, next_case
from core.text.transliteration import cyrillic_edits, latin_edits
from helpers.font_catalog import FontStyle
from helpers.lifetime import is_alive
from ui.dialogs.typing_dialog import TypingDialog
from ui.library.sheet.poem_sheet import PoemSheet
from ui.library.rich_text import replace_in_edit

_FONT_SIZES = (8, 9, 10, 11, 12, 13, 14, 16, 18, 20, 22, 24, 28, 32, 36, 48, 72)
_FONT_BOX_WIDTH = 180
_SIZE_BOX_WIDTH = 64
_SIZE_LIMITS = (4.0, 200.0)
_ALIGNMENT_BUTTONS = (
    ("line/align-left-line.svg", "По левому краю", Qt.AlignmentFlag.AlignLeft),
    ("line/align-center-line.svg", "По центру", Qt.AlignmentFlag.AlignHCenter),
    ("line/align-right-line.svg", "По правому краю", Qt.AlignmentFlag.AlignRight),
    ("line/align-justify-line.svg", "По ширине", Qt.AlignmentFlag.AlignJustify),
)


class FormatBar(ScrollableContainer):
    """Acts on the sheet the cursor was in last."""

    batch_requested = pyqtSignal(object)

    def __init__(self, on_spelling_toggled, parent=None):
        super().__init__(orientation=Qt.Orientation.Horizontal, parent=parent)
        self.toolbar = QToolBar()
        self.toolbar.setObjectName("formatToolbar")
        self.toolbar.setMovable(False)
        self.toolbar.setFloatable(False)
        self.toolbar.setAutoFillBackground(False)
        self.toolbar.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._sheet: PoemSheet | None = None
        self._on_spelling_toggled = on_spelling_toggled
        self._font_box = FontPickerBox()
        self._font_box.setFixedWidth(_FONT_BOX_WIDTH)
        self._font_box.setToolTip("Шрифт")
        self._size_box = QComboBox()
        self._size_box.setEditable(True)
        self._size_box.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self._size_box.addItems([str(size) for size in _FONT_SIZES])
        self._size_box.setFixedWidth(_SIZE_BOX_WIDTH)
        self._size_box.setToolTip("Размер шрифта")
        self.toolbar.addWidget(self._font_box)
        self.toolbar.addWidget(self._size_box)

        self._bold_button = self._add_button("line/bold-line.svg", "Жирный (Ctrl+B)", checkable=True)
        self._italic_button = self._add_button("line/italic-line.svg", "Курсив (Ctrl+I)", checkable=True)
        self._underline_button = self._add_button("line/underline-line.svg", "Подчёркнутый (Ctrl+U)", checkable=True)
        self._strike_button = self._add_button("line/strikethrough-line.svg", "Зачёркнутый", checkable=True)
        color_button = self._add_color_button(
            "line/font-color-line.svg", "Цвет текста", QTextCharFormat.setForeground,
            QTextCharFormat.Property.ForegroundBrush,
        )
        highlight_button = self._add_color_button(
            "line/mark-pen-line.svg", "Цвет выделения", QTextCharFormat.setBackground,
            QTextCharFormat.Property.BackgroundBrush,
        )
        clear_button = self._add_button("line/format-clear-line.svg", "Очистить форматирование (выделение или весь стих)")
        self.toolbar.addSeparator()
        alignment_buttons = []
        for icon_name, tooltip, alignment in _ALIGNMENT_BUTTONS:
            button = self._add_button(icon_name, tooltip)
            button.clicked.connect(partial(self._align, alignment))
            alignment_buttons.append(button)
        self.toolbar.addSeparator()
        script_button = self._add_button(
            "line/translate-2-line.svg", "Сменить письмо: кириллица ⇄ латиница (выделенное или весь стих)"
        )
        punctuation_button = self._add_button(
            "line/text-line.svg", "Исправить пунктуацию: пакетная обработка выделенного или всего стиха"
        )
        case_button = self._add_button(
            "line/case-line.svg", "Название стиха: ВСЕ ПРОПИСНЫЕ ⇄ с большой буквы; имя файла следует за ним"
        )
        self.toolbar.addSeparator()
        typing_button = self._add_button(
            "line/magic-line.svg", "Автоисправление: пакетная обработка этого стиха и настройки при наборе"
        )
        typing_menu = QMenu(typing_button)
        self._batch_action = typing_menu.addAction("Пакетная обработка этого стиха…", self._request_batch)
        typing_menu.addAction("Автоисправление при наборе…", self._open_typing_settings)
        typing_menu.aboutToShow.connect(self._update_batch_action)
        typing_button.setMenu(typing_menu)
        typing_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)

        self._formatting_widgets = (
            self._font_box, self._size_box, self._bold_button, self._italic_button, self._underline_button,
            self._strike_button, color_button, highlight_button, clear_button, *alignment_buttons, case_button,
        )
        self._text_widgets = (script_button, punctuation_button)
        self._font_box.font_chosen.connect(self._set_font)
        self._size_box.textActivated.connect(self._set_size)
        self._size_box.lineEdit().returnPressed.connect(lambda: self._set_size(self._size_box.currentText()))
        self._bold_button.clicked.connect(lambda: self._sheet.body_edit.toggle_bold())
        self._italic_button.clicked.connect(lambda: self._sheet.body_edit.toggle_italic())
        self._underline_button.clicked.connect(lambda: self._sheet.body_edit.toggle_underline())
        self._strike_button.clicked.connect(self._set_strike)
        clear_button.clicked.connect(self._clear_formatting)
        script_button.clicked.connect(self._convert_script)
        punctuation_button.clicked.connect(self._fix_punctuation)
        case_button.clicked.connect(self._toggle_title_case)
        self.set_widget(self.toolbar)
        self.set_sheet(None)

    def set_sheet(self, sheet: PoemSheet | None) -> None:
        """Act on another sheet."""
        self._forget_destroyed_sheet()
        if self._sheet is not None:
            self._sheet.body_edit.currentCharFormatChanged.disconnect(self.refresh)
            self._sheet.body_edit.cursorPositionChanged.disconnect(self.refresh)
        self._sheet = sheet
        if sheet is not None:
            sheet.body_edit.currentCharFormatChanged.connect(self.refresh)
            sheet.body_edit.cursorPositionChanged.connect(self.refresh)
        self.refresh()

    def refresh(self, *_) -> None:
        """Show the formatting at the cursor."""
        self._forget_destroyed_sheet()
        has_text = self._sheet is not None and self._sheet.path is not None
        for widget in self._formatting_widgets:
            widget.setEnabled(has_text and not self._sheet.is_plain_text)
        for widget in self._text_widgets:
            widget.setEnabled(has_text)
        if not has_text:
            return
        edit = self._sheet.body_edit
        text_format = edit.currentCharFormat()
        font = text_format.font().resolve(edit.document().defaultFont())
        self._font_box.set_family(font.family())
        self._size_box.setEditText(f"{font.pointSizeF():g}")
        self._bold_button.setChecked(edit.fontWeight() >= QFont.Weight.DemiBold)
        self._italic_button.setChecked(edit.fontItalic())
        self._underline_button.setChecked(edit.fontUnderline())
        self._strike_button.setChecked(text_format.fontStrikeOut())

    def _forget_destroyed_sheet(self) -> None:
        """Drop the sheet when its widgets were deleted (a removed duplicate): their signals died with them."""
        if self._sheet is not None and not is_alive(self._sheet.body_edit):
            self._sheet = None

    def _add_button(self, icon_name: str, tooltip: str, *, checkable: bool = False) -> IconButton:
        button = IconButton(icon_name, tooltip, checkable=checkable)
        self.toolbar.addWidget(button)
        return button

    def _add_color_button(self, icon_name: str, tooltip: str, apply_brush, brush_property) -> IconButton:
        button = self._add_button(icon_name, tooltip)
        menu = QMenu(button)
        menu.addAction(load_icon(icon_name), "Выбрать цвет…", partial(self._choose_color, apply_brush))
        menu.addAction("Убрать цвет", partial(self._reset_color, brush_property))
        button.setMenu(menu)
        button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        return button

    def _merge_format(self, text_format: QTextCharFormat) -> None:
        self._sheet.body_edit.mergeCurrentCharFormat(text_format)
        self._sheet.body_edit.setFocus()

    def _set_font(self, family: str, style: FontStyle | None) -> None:
        """Set the family; a chosen style also sets bold and italic."""
        text_format = QTextCharFormat()
        text_format.setFontFamilies([family])
        if style is not None:
            text_format.setFontWeight(QFont.Weight.Bold if style.bold else QFont.Weight.Normal)
            text_format.setFontItalic(style.italic)
        self._merge_format(text_format)

    def _set_size(self, text: str) -> None:
        try:
            size = float(text.replace(",", "."))
        except ValueError:
            return
        if _SIZE_LIMITS[0] <= size <= _SIZE_LIMITS[1]:
            text_format = QTextCharFormat()
            text_format.setFontPointSize(size)
            self._merge_format(text_format)

    def _set_strike(self, checked: bool) -> None:
        text_format = QTextCharFormat()
        text_format.setFontStrikeOut(checked)
        self._merge_format(text_format)

    def _choose_color(self, apply_brush) -> None:
        color = QColorDialog.getColor(QColor("#c00000"), self.window(), "Цвет")
        if color.isValid():
            text_format = QTextCharFormat()
            apply_brush(text_format, color)
            self._merge_format(text_format)

    def _reset_color(self, brush_property) -> None:
        """Remove the color property from every selected character."""
        edit = self._sheet.body_edit
        cursor = edit.textCursor()
        if not cursor.hasSelection():
            text_format = edit.currentCharFormat()
            text_format.clearProperty(brush_property)
            edit.setCurrentCharFormat(text_format)
            return
        cursor.beginEditBlock()
        piece = QTextCursor(edit.document())
        for position in range(cursor.selectionStart(), cursor.selectionEnd()):
            piece.setPosition(position)
            piece.setPosition(position + 1, QTextCursor.MoveMode.KeepAnchor)
            text_format = piece.charFormat()
            if text_format.hasProperty(brush_property):
                text_format.clearProperty(brush_property)
                piece.setCharFormat(text_format)
        cursor.endEditBlock()

    def _clear_formatting(self) -> None:
        edit = self._sheet.body_edit
        cursor = edit.textCursor()
        if not cursor.hasSelection():
            cursor.select(QTextCursor.SelectionType.Document)
        cursor.beginEditBlock()
        cursor.setCharFormat(QTextCharFormat())
        cursor.setBlockFormat(QTextBlockFormat())
        cursor.endEditBlock()
        edit.setCurrentCharFormat(QTextCharFormat())

    def _align(self, alignment) -> None:
        self._sheet.body_edit.setAlignment(alignment)
        self._sheet.body_edit.setFocus()

    def _convert_script(self) -> None:
        sheet = self._sheet
        selected = sheet.selected_text()
        sample = selected or f"{sheet.title_edit.text()}\n{sheet.body_edit.toPlainText()}"
        to_cyrillic = detect_language(sample) == "Latin"
        find_edits = cyrillic_edits if to_cyrillic else latin_edits
        self._apply_to_sheet(find_edits)

    def _toggle_title_case(self) -> None:
        sheet = self._sheet
        title = sheet.title_edit.text()
        sheet.title_edit.setText(change_case(title, next_case(title)))
        sheet.save_with_rename()

    def _fix_punctuation(self) -> None:
        self._apply_to_sheet(punctuation_edits)

    def _apply_to_sheet(self, find_edits) -> None:
        """Change the selection, or the title and the whole text."""
        sheet = self._sheet
        if not sheet.selected_text():
            title = apply_to_text(sheet.title_edit.text(), find_edits)
            if title != sheet.title_edit.text():
                sheet.title_edit.setText(title)
        replace_in_edit(sheet.body_edit, find_edits, selection_only=True)

    def _update_batch_action(self) -> None:
        """The batch change works on poems of the library only: it keeps backups there and renames files."""
        self._forget_destroyed_sheet()
        sheet = self._sheet
        self._batch_action.setEnabled(
            sheet is not None and sheet.path is not None and sheet.path.is_relative_to(sheet.root)
        )

    def _request_batch(self) -> None:
        self.batch_requested.emit(self._sheet.path)

    def _open_typing_settings(self) -> None:
        dialog = TypingDialog(self)
        if dialog.exec() == QDialog.DialogCode.Accepted and "spell_check" in dialog.apply():
            self._on_spelling_toggled()
