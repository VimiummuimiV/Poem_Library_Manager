"""The dialog of a batch change: any steps can be ticked together, for every file in the selection."""

from PyQt6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QGridLayout,
    QGroupBox,
    QLabel,
    QRadioButton,
    QVBoxLayout,
)

from components.font_picker.font_picker_box import FontPickerBox
from core.models import DEFAULT_FONT_FAMILY
from core.text.batch_plan import BatchPlan
from core.text.spelling import spell_checker
from ui.dialogs.text_options import (
    CAPITALIZATION_OPTIONS,
    CLEANUP_HINT,
    MIXED_LETTERS_HINT,
    SPACE_AFTER_MARK_HINT,
    TITLE_CASE_OPTIONS,
)

RESAVE_HINT = (
    "Каждый выбранный файл записывается заново, как его пишет программа сейчас: так уходят отступы и\n"
    "свойства, оставшиеся от старого формата. Текст не меняется; копии оригиналов лежат в backups."
)
RENAME_HINT = (
    "Имена файлов меняются только шагами, которые затрагивают буквы: смена алфавита, румынские буквы, "
    "похожие буквы другого алфавита и регистр названия. Знаки препинания, чистка и шрифты имён не касаются. "
    "Номер в начале имени остаётся."
)
_SCRIPTS = (("", "Не менять"), ("Latin", "В латиницу"), ("Cyrillic", "В кириллицу"))
_TITLE_CASE_CHOICES = (("", "Не менять"), *TITLE_CASE_OPTIONS)
_CAPITALIZATION_CHOICES = (("", "Не менять"), *CAPITALIZATION_OPTIONS)


class BatchDialog(QDialog):
    """Asks which steps to apply; the plan it was given is only what is ticked at the start."""

    def __init__(self, file_count: int, plan: BatchPlan, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Пакетная обработка")
        script_box, self._script_buttons = self._radio_box("Письмо", _SCRIPTS, plan.script)
        title_case_box, self._title_case = self._combo_box(
            _TITLE_CASE_CHOICES, plan.title_case, "Регистр названия стиха"
        )
        capitalization_box, self._capitalization = self._combo_box(
            _CAPITALIZATION_CHOICES, plan.capitalization_mode, "Заглавные буквы в тексте"
        )
        self._letters_box = QCheckBox("Румынские буквы: ș ț ă â î")
        self._letters_box.setChecked(plan.romanian_letters and spell_checker.is_ready)
        self._letters_box.setEnabled(spell_checker.is_ready)
        if not spell_checker.is_ready:
            self._letters_box.setToolTip("Словарь ещё загружается")
        self._dashes_box = QCheckBox("Тире и дефисы")
        self._commas_box = QCheckBox("Пробел после знаков препинания")
        self._commas_box.setToolTip(SPACE_AFTER_MARK_HINT)
        self._ellipsis_box = QCheckBox("Многоточие …")
        self._cleanup_box = QCheckBox("Чистка пробелов и посторонних символов")
        self._cleanup_box.setToolTip(CLEANUP_HINT)
        self._mixed_box = QCheckBox("Латиница и кириллица в одном слове")
        self._mixed_box.setToolTip(MIXED_LETTERS_HINT)
        for box, value in (
            (self._dashes_box, plan.dashes),
            (self._commas_box, plan.commas),
            (self._ellipsis_box, plan.ellipsis),
            (self._cleanup_box, plan.cleanup),
            (self._mixed_box, plan.mixed_letters),
        ):
            box.setChecked(value)
        self._title_font = self._font_row("Шрифт названий", plan.title_font)
        self._body_font = self._font_row("Шрифт текста", plan.body_font)
        self._rename_box = QCheckBox("Менять буквы и регистр и в именах файлов")
        self._rename_box.setToolTip(RENAME_HINT)
        self._rename_box.setChecked(plan.rename_files)
        self._resave_box = QCheckBox("Пересохранить файлы в текущем формате (поля, отступы, шрифты)")
        self._resave_box.setToolTip(RESAVE_HINT)
        self._resave_box.setChecked(plan.resave)
        note = QLabel(f"Файлов: {file_count}. Исходные версии изменяемых файлов сохраняются в папке backups.")
        note.setWordWrap(True)
        self._buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)

        text_box = QGroupBox("Текст")
        text_layout = QVBoxLayout(text_box)
        text_boxes = (
            self._letters_box,
            self._mixed_box,
            self._dashes_box,
            self._commas_box,
            self._ellipsis_box,
            self._cleanup_box,
        )
        for box in text_boxes:
            text_layout.addWidget(box)
        font_box = QGroupBox("Шрифт (жирность, курсив, размер и цвет не меняются)")
        font_layout = QGridLayout(font_box)
        for row, (check, combo) in enumerate((self._title_font, self._body_font)):
            font_layout.addWidget(check, row, 0)
            font_layout.addWidget(combo, row, 1)
        font_layout.setColumnStretch(1, 1)
        main_layout = QVBoxLayout(self)
        for widget in (
            script_box,
            text_box,
            title_case_box,
            capitalization_box,
            font_box,
            self._resave_box,
            self._rename_box,
            note,
            self._buttons,
        ):
            main_layout.addWidget(widget)
        self._buttons.accepted.connect(self.accept)
        self._buttons.rejected.connect(self.reject)
        for control in (
            *self._script_buttons.values(),
            self._title_case,
            self._capitalization,
            *text_boxes,
            self._title_font[0],
            self._body_font[0],
            self._resave_box,
        ):
            signal = control.currentIndexChanged if isinstance(control, QComboBox) else control.toggled
            signal.connect(self._update_buttons)
        self._update_buttons()
        self.setSizeGripEnabled(False)
        self.setFixedSize(self.sizeHint())

    def plan(self) -> BatchPlan:
        """Return the plan of what is ticked."""
        return BatchPlan(
            script=self._checked(self._script_buttons),
            romanian_letters=self._letters_box.isChecked(),
            dashes=self._dashes_box.isChecked(),
            commas=self._commas_box.isChecked(),
            ellipsis=self._ellipsis_box.isChecked(),
            cleanup=self._cleanup_box.isChecked(),
            mixed_letters=self._mixed_box.isChecked(),
            title_case=self._title_case.currentData(),
            capitalization_mode=self._capitalization.currentData(),
            title_font=self._family(self._title_font),
            body_font=self._family(self._body_font),
            rename_files=self._rename_box.isChecked(),
            resave=self._resave_box.isChecked(),
        )

    def _radio_box(
        self, title: str, options: tuple[tuple[str, str], ...], selected: str
    ) -> tuple[QGroupBox, dict[str, QRadioButton]]:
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

    def _combo_box(
        self, options: tuple[tuple[str, str], ...], selected: str, label: str
    ) -> tuple[QGroupBox, QComboBox]:
        box = QGroupBox(label)
        layout = QVBoxLayout(box)
        combo = QComboBox(box)
        for mode, text in options:
            combo.addItem(text, mode)
        combo.setCurrentIndex(max(0, combo.findData(selected)))
        layout.addWidget(combo)
        return box, combo

    def _checked(self, buttons: dict[str, QRadioButton]) -> str:
        return next(key for key, button in buttons.items() if button.isChecked())

    def _font_row(self, label: str, family: str | None) -> tuple[QCheckBox, FontPickerBox]:
        check = QCheckBox(label)
        combo = FontPickerBox()
        combo.set_family(family or DEFAULT_FONT_FAMILY)
        check.setChecked(family is not None)
        combo.setEnabled(family is not None)
        check.toggled.connect(combo.setEnabled)
        return check, combo

    def _family(self, row: tuple[QCheckBox, FontPickerBox]) -> str | None:
        check, combo = row
        return combo.family() if check.isChecked() else None

    def _update_buttons(self) -> None:
        """Enable OK only when at least one step will change something."""
        self._buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(not self.plan().is_empty())
