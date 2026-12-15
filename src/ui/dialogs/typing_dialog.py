"""The capitalization and automatic text fixes used while writing poems."""

from PyQt6.QtWidgets import QCheckBox, QComboBox, QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QVBoxLayout

from core.text.capitalization import CAPITALIZE_OFF, CAPITALIZE_PARAGRAPHS
from core.text.punctuation import QUOTE_STYLES
from core.text.title_case import SENTENCE
from settings.config import config
from ui.dialogs.text_options import (
    CAPITALIZATION_OPTIONS,
    CLEANUP_HINT,
    MIXED_LETTERS_HINT,
    SPACE_AFTER_MARK_HINT,
    TITLE_CASE_OPTIONS,
)

# (setting, text, hint); the settings live in settings/config.json
OPTIONS = (
    (
        "spell_check",
        "Проверка орфографии (латиница)",
        "Ошибки подчёркиваются; варианты исправления доступны в контекстном меню и панели F7",
    ),
    (
        "autocorrect",
        "Автоисправление румынских диакритических знаков",
        "Восстанавливает ș, ț, ă, â и î, если найден единственный подходящий вариант; Ctrl+Z отменяет исправление",
    ),
    ("fix_mixed_letters", "Замена похожих букв другого алфавита", MIXED_LETTERS_HINT),
    ("live_cleanup", "Чистка пробелов и посторонних символов", CLEANUP_HINT),
    (
        "live_dashes",
        "Замена дефиса между пробелами на тире (–)",
        "Если перед дефисом и после него есть пробелы, они сохраняются, а дефис заменяется на тире",
    ),
    (
        "auto_comma_space",
        "Автоматический пробел после знаков препинания",
        SPACE_AFTER_MARK_HINT + " Пробел не удаляется при стирании запятой.",
    ),
    (
        "live_quotes",
        "Типографские кавычки при наборе („…” и «…»)",
        "Прямая кавычка становится „…” в латинице и «…» в кириллице: открывающая в начале строки и после пробела, тире "
        "или скобки, иначе закрывающая",
    ),
    (
        "live_ellipsis",
        "Замена трёх точек на многоточие (…)",
        "Три последовательные точки автоматически заменяются типографским многоточием",
    ),
)


class TypingDialog(QDialog):
    """Ticks for the fixes made while typing; Ok saves them."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Автоисправление при наборе")
        self._boxes: dict[str, QCheckBox] = {}
        main_layout = QVBoxLayout(self)
        capitalization_layout = QHBoxLayout()
        capitalization_layout.addWidget(QLabel("Заглавные буквы в тексте"))
        self._capitalization = QComboBox()
        for mode, label in (*CAPITALIZATION_OPTIONS, (CAPITALIZE_OFF, "Без автозаглавных")):
            self._capitalization.addItem(label, mode)
        self._capitalization.setCurrentIndex(
            max(0, self._capitalization.findData(config.get("capitalization_mode", CAPITALIZE_PARAGRAPHS)))
        )
        self._capitalization.setToolTip("Выберите, когда первая буква автоматически становится заглавной.")
        capitalization_layout.addWidget(self._capitalization, 1)
        main_layout.addLayout(capitalization_layout)
        title_case_layout = QHBoxLayout()
        title_case_layout.addWidget(QLabel("Регистр названия стиха"))
        self._title_case = QComboBox()
        for mode, label in TITLE_CASE_OPTIONS:
            self._title_case.addItem(label, mode)
        title_case_index = self._title_case.findData(config.get("title_case_mode", SENTENCE))
        self._title_case.setCurrentIndex(
            title_case_index if title_case_index >= 0 else self._title_case.findData(SENTENCE)
        )
        self._title_case.setToolTip("Выберите, как автоматически оформлять название стиха.")
        title_case_layout.addWidget(self._title_case, 1)
        main_layout.addLayout(title_case_layout)
        for key, text, hint in OPTIONS:
            box = QCheckBox(text)
            box.setChecked(config.get(key))
            box.setToolTip(hint)
            self._boxes[key] = box
            main_layout.addWidget(box)
            if key == "live_quotes":
                self._quote_style = QComboBox()
                for style, (label, _pair) in QUOTE_STYLES.items():
                    self._quote_style.addItem(label, style)
                self._quote_style.setCurrentIndex(max(0, self._quote_style.findData(config.get("quote_style"))))
                self._quote_style.setEnabled(box.isChecked())
                box.toggled.connect(self._quote_style.setEnabled)
                main_layout.addWidget(self._quote_style)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        main_layout.addWidget(buttons)
        self.setSizeGripEnabled(False)
        self.setFixedSize(self.sizeHint())

    def apply(self) -> set[str]:
        """Save what is ticked; returns the settings that changed."""
        changed = {key for key, box in self._boxes.items() if box.isChecked() != config.get(key)}
        for key in changed:
            config.set(key, self._boxes[key].isChecked())
        capitalization_mode = self._capitalization.currentData()
        if capitalization_mode != config.get("capitalization_mode", CAPITALIZE_PARAGRAPHS):
            config.set("capitalization_mode", capitalization_mode)
            changed.add("capitalization_mode")
        title_case_mode = self._title_case.currentData()
        if title_case_mode != config.get("title_case_mode", SENTENCE):
            config.set("title_case_mode", title_case_mode)
            changed.add("title_case_mode")
        style = self._quote_style.currentData()
        if style != config.get("quote_style"):
            config.set("quote_style", style)
            changed.add("quote_style")
        return changed
