"""A small card with a number and its caption."""

from PyQt6.QtWidgets import QFrame, QLabel, QVBoxLayout


class StatCard(QFrame):
    """Shows one counter of the analysis."""

    def __init__(self, caption: str, parent=None):
        super().__init__(parent)
        self.setObjectName("statCard")
        self._value_label = QLabel("–")
        self._value_label.setObjectName("statValue")
        caption_label = QLabel(caption)
        caption_label.setObjectName("statCaption")
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(12, 6, 12, 6)
        main_layout.setSpacing(0)
        main_layout.addWidget(self._value_label)
        main_layout.addWidget(caption_label)

    def set_value(self, value: int | None) -> None:
        """Show the number, or a dash for none."""
        self._value_label.setText("–" if value is None else str(value))
