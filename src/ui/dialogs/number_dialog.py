"""Choose the number of one poem: pick a free one or type any."""
from pathlib import Path

from PyQt6.QtGui import QIntValidator
from PyQt6.QtWidgets import QCheckBox, QComboBox, QDialog, QDialogButtonBox, QLabel, QPushButton, QVBoxLayout

from core.storage.numbering import free_numbers, taken_numbers

_MAXIMUM_NUMBER = 9999
_MINIMUM_WIDTH = 440


class NumberDialog(QDialog):
    """The next free number is preselected; a used one is allowed only by moving the others further."""

    def __init__(self, path: Path, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Номер в папке")
        self.setMinimumWidth(_MINIMUM_WIDTH)
        self._taken = taken_numbers(path.parent, path)
        name_label = QLabel(path.stem)
        name_label.setWordWrap(True)
        self._number_box = QComboBox()
        self._number_box.setEditable(True)
        self._number_box.addItems([str(number) for number in free_numbers(path.parent, path)])
        self._number_box.lineEdit().setValidator(QIntValidator(1, _MAXIMUM_NUMBER, self))
        self._state_label = QLabel()
        self._state_label.setObjectName("mutedLabel")
        self._state_label.setWordWrap(True)
        self._shift_box = QCheckBox("Вставить на это место, а следующие сдвинуть дальше")
        buttons = QDialogButtonBox()
        self._apply_button = QPushButton("Применить")
        buttons.addButton(self._apply_button, QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton("Отмена", QDialogButtonBox.ButtonRole.RejectRole)

        main_layout = QVBoxLayout(self)
        for widget in (name_label, self._number_box, self._state_label, self._shift_box, buttons):
            main_layout.addWidget(widget)
        self._number_box.editTextChanged.connect(self._refresh)
        self._shift_box.toggled.connect(self._refresh)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self._refresh()

    def number(self) -> int:
        """The chosen number, 0 while the box is empty."""
        text = self._number_box.currentText()
        return int(text) if text.isdecimal() else 0

    def _refresh(self) -> None:
        number = self.number()
        occupant = self._taken.get(number)
        self._shift_box.setVisible(occupant is not None)
        if not number:
            self._state_label.setText("Введи номер")
        elif occupant is None:
            self._state_label.setText("Номер свободен")
        else:
            self._state_label.setText(f"Номер занят: {occupant.stem}")
        self._apply_button.setEnabled(bool(number) and (occupant is None or self._shift_box.isChecked()))
