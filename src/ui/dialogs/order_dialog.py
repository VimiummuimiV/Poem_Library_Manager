"""Drag the poems of a folder into order; the files get the numbers of that order."""

from pathlib import Path

from PyQt6.QtWidgets import QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QSpinBox, QVBoxLayout

from ui.dialogs.poem_order_list import PoemOrderList

_SIZE = (620, 560)
_MAXIMUM_NUMBER = 9999


class OrderDialog(QDialog):
    """Checked poems are numbered from the top; unchecked ones lose their number."""

    def __init__(self, folder: Path, poems: list[Path], parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Порядок стихов: {folder.name}")
        self.resize(*_SIZE)
        hint_label = QLabel(
            "Перетащи стихи в нужном порядке. Отмеченные получат номера подряд, у снятых номер уберётся."
        )
        hint_label.setWordWrap(True)
        self._order_list = PoemOrderList(folder)
        self._order_list.add_paths(poems)
        self._start_box = QSpinBox()
        self._start_box.setRange(1, _MAXIMUM_NUMBER)
        buttons = QDialogButtonBox()
        buttons.addButton("Пронумеровать", QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton("Отмена", QDialogButtonBox.ButtonRole.RejectRole)

        start_layout = QHBoxLayout()
        start_layout.addWidget(QLabel("Начать с номера"))
        start_layout.addWidget(self._start_box)
        start_layout.addStretch()
        main_layout = QVBoxLayout(self)
        main_layout.addWidget(hint_label)
        main_layout.addWidget(self._order_list, 1)
        main_layout.addLayout(start_layout)
        main_layout.addWidget(buttons)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

    def numbers(self) -> dict[Path, int | None]:
        """The number of every listed file."""
        numbers: dict[Path, int | None] = dict.fromkeys(self._order_list.unchecked_paths())
        for number, path in enumerate(self._order_list.checked_paths(), self._start_box.value()):
            numbers[path] = number
        return numbers
