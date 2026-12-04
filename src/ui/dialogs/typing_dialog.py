"""The settings of what the editor fixes while you type: one tick for each, so a new one is one more line of OPTIONS."""
from PyQt6.QtWidgets import QCheckBox, QDialog, QDialogButtonBox, QVBoxLayout

from settings.config import config

# (setting, text, hint); the settings live in settings/config.json
OPTIONS = (
    ("spell_check", "Проверка орфографии (латиница)", "Ошибки подчёркиваются; варианты исправления доступны в контекстном меню и панели F7"),
    ("autocorrect", "Автоисправление румынских диакритических знаков", "Восстанавливает ș, ț, ă, â и î, если найден единственный подходящий вариант; Ctrl+Z отменяет исправление"),
    ("live_dashes", "Замена дефиса между пробелами на тире (–)", "Если перед дефисом и после него есть пробелы, они сохраняются, а дефис заменяется на тире"),
    ("auto_comma_space", "Автоматический пробел после запятой", "После ввода запятой добавляется пробел; он не удаляется при стирании запятой"),
    ("live_ellipsis", "Замена трёх точек на многоточие (…)", "Три последовательные точки автоматически заменяются типографским многоточием"),
)


class TypingDialog(QDialog):
    """Ticks for the fixes made while typing; Ok saves them."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Автоисправление при наборе")
        self._boxes: dict[str, QCheckBox] = {}
        main_layout = QVBoxLayout(self)
        for key, text, hint in OPTIONS:
            box = QCheckBox(text)
            box.setChecked(config.get(key))
            box.setToolTip(hint)
            self._boxes[key] = box
            main_layout.addWidget(box)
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
        return changed
