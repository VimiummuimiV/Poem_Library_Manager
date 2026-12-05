"""The dialog of a batch change: any steps can be ticked together, for every file in the selection."""
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QButtonGroup, QCheckBox, QDialog, QDialogButtonBox, QFontComboBox, QGridLayout, QGroupBox, QLabel,
    QRadioButton, QVBoxLayout,
)

from core.models import DEFAULT_FONT_FAMILY
from core.text.batch_plan import BatchPlan
from core.text.spelling import spell_checker
from core.text.title_case import SENTENCE, UPPER

_SCRIPTS = (("", "Не менять"), ("Latin", "В латиницу"), ("Cyrillic", "В кириллицу"))
_TITLE_CASES = (("", "Не менять"), (UPPER, "ВСЕ ПРОПИСНЫЕ"), (SENTENCE, "С большой буквы, дальше строчные"))


class BatchDialog(QDialog):
    """Asks which steps to apply; the plan it was given is only what is ticked at the start."""

    def __init__(self, file_count: int, plan: BatchPlan, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Пакетная обработка")
        script_box, self._script_buttons = self._radio_box("Письмо", _SCRIPTS, plan.script)
        title_box, self._title_buttons = self._radio_box(
            "Регистр названия (в стихе и в имени файла)", _TITLE_CASES, plan.title_case
        )
        self._letters_box = QCheckBox("Румынские буквы: ș ț ă â î")
        self._letters_box.setChecked(plan.romanian_letters and spell_checker.is_ready)
        self._letters_box.setEnabled(spell_checker.is_ready)
        if not spell_checker.is_ready:
            self._letters_box.setToolTip("Словарь ещё загружается")
        self._dashes_box = QCheckBox("Тире и дефисы")
        self._commas_box = QCheckBox("Пробел после запятой")
        self._ellipsis_box = QCheckBox("Многоточие …")
        for box, value in ((self._dashes_box, plan.dashes), (self._commas_box, plan.commas), (self._ellipsis_box, plan.ellipsis)):
            box.setChecked(value)
        self._title_font = self._font_row("Шрифт названий", plan.title_font)
        self._body_font = self._font_row("Шрифт текста", plan.body_font)
        self._rename_box = QCheckBox("Менять и имена файлов (для письма, букв и названий)")
        self._rename_box.setChecked(plan.rename_files)
        note = QLabel(f"Файлов: {file_count}. Исходные версии изменяемых файлов сохраняются в папке backups.")
        note.setWordWrap(True)
        self._buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)

        text_box = QGroupBox("Текст")
        text_layout = QVBoxLayout(text_box)
        for box in (self._letters_box, self._dashes_box, self._commas_box, self._ellipsis_box):
            text_layout.addWidget(box)
        font_box = QGroupBox("Шрифт (жирность, курсив, размер и цвет не меняются)")
        font_layout = QGridLayout(font_box)
        for row, (check, combo) in enumerate((self._title_font, self._body_font)):
            font_layout.addWidget(check, row, 0)
            font_layout.addWidget(combo, row, 1)
        font_layout.setColumnStretch(1, 1)
        main_layout = QVBoxLayout(self)
        for widget in (script_box, text_box, title_box, font_box, self._rename_box, note, self._buttons):
            main_layout.addWidget(widget)
        self._buttons.accepted.connect(self.accept)
        self._buttons.rejected.connect(self.reject)
        for control in (*self._script_buttons.values(), *self._title_buttons.values(), self._letters_box, self._dashes_box, self._commas_box,
                        self._ellipsis_box, self._title_font[0], self._body_font[0]):
            control.toggled.connect(self._update_buttons)
        self._update_buttons()
        self.setSizeGripEnabled(False)
        self.setFixedSize(self.sizeHint())

    def plan(self) -> BatchPlan:
        """Return the plan of what is ticked."""
        return BatchPlan(
            script=self._checked(self._script_buttons), romanian_letters=self._letters_box.isChecked(),
            dashes=self._dashes_box.isChecked(), commas=self._commas_box.isChecked(),
            ellipsis=self._ellipsis_box.isChecked(), title_case=self._checked(self._title_buttons),
            title_font=self._family(self._title_font), body_font=self._family(self._body_font),
            rename_files=self._rename_box.isChecked(),
        )

    def _radio_box(self, title: str, options: tuple[tuple[str, str], ...], selected: str) -> tuple[QGroupBox, dict[str, QRadioButton]]:
        box = QGroupBox(title)
        layout = QVBoxLayout(box)
        group = QButtonGroup(box)
        buttons = {}
        for key, label in options:
            button = QRadioButton(label)
            button.setChecked(key == selected)
            group.addButton(button)
            layout.addWidget(button)
            buttons[key] = button
        return box, buttons

    def _checked(self, buttons: dict[str, QRadioButton]) -> str:
        return next(key for key, button in buttons.items() if button.isChecked())

    def _font_row(self, label: str, family: str | None) -> tuple[QCheckBox, QFontComboBox]:
        check = QCheckBox(label)
        combo = QFontComboBox()
        combo.setCurrentFont(QFont(family or DEFAULT_FONT_FAMILY))
        check.setChecked(family is not None)
        combo.setEnabled(family is not None)
        check.toggled.connect(combo.setEnabled)
        return check, combo

    def _family(self, row: tuple[QCheckBox, QFontComboBox]) -> str | None:
        check, combo = row
        return combo.currentFont().family() if check.isChecked() else None

    def _update_buttons(self) -> None:
        self._buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(not self.plan().is_empty())
