"""A label that shortens its text in the middle instead of forcing the window wide."""

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QLabel, QSizePolicy


class ElidedLabel(QLabel):
    """Shows a long text (a path) elided to the available width; the tooltip holds the full text."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._full_text = ""
        self.setObjectName("mutedLabel")
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def set_full_text(self, text: str) -> None:
        """Set the text to show."""
        self._full_text = text
        self.setToolTip(text)
        self._elide()

    def resizeEvent(self, event):
        """Re-elide the text for the new width."""
        super().resizeEvent(event)
        self._elide()

    def _elide(self) -> None:
        self.setText(self.fontMetrics().elidedText(self._full_text, Qt.TextElideMode.ElideMiddle, self.width()))
