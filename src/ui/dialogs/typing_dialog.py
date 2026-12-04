"""The settings of what the editor fixes while you type: one tick for each, so a new one is one more line of OPTIONS."""
from PyQt6.QtWidgets import QCheckBox, QDialog, QDialogButtonBox, QVBoxLayout

from settings.config import config

# (setting, text, hint); the settings live in settings/config.json
OPTIONS = (
    ("spell_check", "Проверка орфографии (латиница)", "Неверные слова подчёркиваются; правый щелчок и F7 предлагают замену"),
    ("autocorrect", "Диакритика: ș ț ă â î", "Слово без этих букв исправляется, когда подходит один вариант; Ctrl+Z отменяет"),
    ("live_dashes", "Тире: дефис между пробелами становится –", ""),
    ("auto_comma_space", "Пробел после запятой", "Ставится сам и не стирается"),
    ("live_ellipsis", "Многоточие: три точки становятся …", ""),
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

    def apply(self) -> set[str]:
        """Save what is ticked; returns the settings that changed."""
        changed = {key for key, box in self._boxes.items() if box.isChecked() != config.get(key)}
        for key in changed:
            config.set(key, self._boxes[key].isChecked())
        return changed
