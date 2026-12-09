"""A box that shows the family of the text and opens the font picker instead of a drop-down list."""

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QComboBox

from components.font_picker.font_picker import FontPicker
from helpers.font_catalog import font_catalog
from helpers.lifetime import run_after_delay

_MINIMUM_CHARACTERS = 20
_OPEN_DELAY_MS = 20  # a popup shown in the turn it was built is closed at once, so the first click did nothing


class FontPickerBox(QComboBox):
    """Shows one family; its drop-down is the FontPicker, built when it is first opened."""

    font_chosen = pyqtSignal(str, object)  # the family and its FontStyle, None for the family itself

    def __init__(self, parent=None):
        super().__init__(parent)
        self._picker: FontPicker | None = None
        self.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(_MINIMUM_CHARACTERS)
        font_catalog().warm_up()

    def family(self) -> str:
        """Return the family shown."""
        return self.currentText()

    def set_family(self, family: str) -> None:
        """Show a family."""
        if family != self.currentText():
            self.clear()
            self.addItem(family)

    def showPopup(self) -> None:
        """Open the font picker under the box; a second click on the box closes it (see FontPicker.mousePressEvent)."""
        if self._picker is None:
            self._picker = FontPicker(self)
            self._picker.font_chosen.connect(self._on_chosen)
        run_after_delay(self, _OPEN_DELAY_MS, self._open_picker)

    def _open_picker(self) -> None:
        self._picker.open_below(self, self.currentText())

    def _on_chosen(self, family: str, style) -> None:
        self.set_family(family)
        self.font_chosen.emit(family, style)
