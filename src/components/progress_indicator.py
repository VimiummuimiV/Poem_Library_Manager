"""A reusable caption and progress bar for background operations."""
from PyQt6.QtWidgets import QLabel, QProgressBar, QVBoxLayout, QWidget


class ProgressIndicator(QWidget):
    """Show the current background operation and its progress."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._label = QLabel()
        self._label.setObjectName("mutedLabel")
        self._bar = QProgressBar()
        self._bar.setObjectName("progressIndicatorBar")
        self._bar.setTextVisible(False)
        self._bar.setFixedHeight(4)
        self._bar.hide()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.addWidget(self._label)
        layout.addWidget(self._bar)
        self._label.hide()

    def set_message(self, message: str) -> None:
        """Show an idle status message without the progress bar."""
        self._bar.hide()
        self._label.setText(message)
        self._label.setVisible(bool(message))

    def set_busy(self, message: str) -> None:
        """Show an indeterminate progress bar for an operation with unknown duration."""
        self._label.setText(message)
        self._label.show()
        self._bar.setRange(0, 0)
        self._bar.show()

    def set_progress(self, message: str, current: int, total: int) -> None:
        """Show determinate progress for an operation with a known number of steps."""
        self._label.setText(f"{message}: {current}/{total}")
        self._label.show()
        self._bar.setRange(0, max(total, 1))
        self._bar.setValue(min(current, total))
        self._bar.show()

    def finish(self, message: str = "") -> None:
        """Hide the bar and optionally leave a completion message."""
        self.set_message(message)
