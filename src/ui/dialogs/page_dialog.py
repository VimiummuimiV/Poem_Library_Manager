"""The page margins of every DOCX the program writes: poems, collections and exports."""
from PyQt6.QtWidgets import QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QVBoxLayout

from settings.config import config

_MAX_MARGIN = 8.0
_STEP = 0.1
_CUSTOM_LABEL = "Свои"
# (setting, label); the settings live in settings/config.json, in centimeters
_MARGINS = (
    ("margin_top", "Верхнее"),
    ("margin_bottom", "Нижнее"),
    ("margin_left", "Левое"),
    ("margin_right", "Правое"),
)
# (name, top, bottom, left, right); the first four are the presets of Word
_PRESETS = (
    ("Обычные", 2.54, 2.54, 2.54, 2.54),
    ("Узкие", 1.27, 1.27, 1.27, 1.27),
    ("Средние", 2.54, 2.54, 1.91, 1.91),
    ("Широкие", 2.54, 2.54, 5.08, 5.08),
    ("Как в программе по умолчанию", 2.54, 2.54, 3.18, 3.18),
)


class PageDialog(QDialog):
    """Four margins in centimeters, as in Word, with presets; Ok saves them."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Поля страницы")
        self._boxes: dict[str, QDoubleSpinBox] = {}
        self._preset_box = QComboBox()
        self._preset_box.addItem(_CUSTOM_LABEL, None)
        for name, *margins in _PRESETS:
            self._preset_box.addItem(name, tuple(margins))
        form_layout = QFormLayout()
        form_layout.addRow("Шаблон", self._preset_box)
        for key, label in _MARGINS:
            box = QDoubleSpinBox()
            box.setRange(0.0, _MAX_MARGIN)
            box.setSingleStep(_STEP)
            box.setDecimals(2)
            box.setSuffix(" см")
            box.setValue(config.get(key))
            box.valueChanged.connect(self._select_matching_preset)
            self._boxes[key] = box
            form_layout.addRow(label, box)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        main_layout = QVBoxLayout(self)
        main_layout.addLayout(form_layout)
        main_layout.addWidget(buttons)
        self._select_matching_preset()
        self._preset_box.activated.connect(self._apply_preset)
        self.setSizeGripEnabled(False)
        self.setFixedSize(self.sizeHint())

    def apply(self) -> bool:
        """Save the margins; returns True when any of them changed."""
        changed = False
        for key, box in self._boxes.items():
            value = round(box.value(), 2)
            changed = changed or value != config.get(key)
            config.set(key, value)
        return changed

    def _apply_preset(self, index: int) -> None:
        margins = self._preset_box.itemData(index)
        if margins is None:
            return
        for box, value in zip(self._boxes.values(), margins):
            box.setValue(value)

    def _select_matching_preset(self) -> None:
        current = tuple(round(box.value(), 2) for box in self._boxes.values())
        matching = [
            index for index in range(1, self._preset_box.count())
            if tuple(self._preset_box.itemData(index)) == current
        ]
        self._preset_box.setCurrentIndex(matching[0] if matching else 0)
