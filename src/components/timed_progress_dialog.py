"""A modal progress dialog that cannot be stretched and shows how long the task has been running."""
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QProgressDialog, QWidget

from helpers.elapsed import ElapsedClock

_WIDTH = 360


class TimedProgressDialog(QProgressDialog):
    """Shows the title with the running time; a maximum of 0 makes the bar endless."""

    def __init__(self, title: str, maximum: int, parent: QWidget):
        super().__init__(title, "", 0, maximum, parent)
        self.setCancelButton(None)
        self.setWindowModality(Qt.WindowModality.WindowModal)
        self.setMinimumDuration(0)
        self.setAutoClose(False)
        self.setAutoReset(False)
        self._clock = ElapsedClock(self)
        self._clock.show_in(self.setLabelText, title)
        self.setFixedSize(_WIDTH, self.sizeHint().height())

    def elapsed_text(self) -> str:
        """Return the time since the dialog was made as a readable duration."""
        return self._clock.text()

    def exec(self) -> int:
        """Run until the task accepts the dialog; the hidden dialog stays a child, so its clock stops here."""
        result = super().exec()
        self._clock.stop()
        return result
