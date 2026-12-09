"""A reusable caption and progress bar for background operations."""

from PyQt6.QtWidgets import QLabel, QProgressBar, QVBoxLayout, QWidget

from helpers.elapsed import ElapsedClock


class ProgressIndicator(QWidget):
    """Show the current background operation, its progress and how long it has been running."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._label = QLabel()
        self._label.setObjectName("mutedLabel")
        self._text = ""
        self._clock = ElapsedClock(self)
        self._clock.ticked.connect(self._show_text)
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
        """Show an idle status message without the progress bar; the clock stops."""
        self._clock.stop()
        self._bar.hide()
        self._label.setText(message)
        self._label.setVisible(bool(message))

    def set_busy(self, message: str) -> None:
        """Show an indeterminate progress bar for an operation with unknown duration."""
        self._text = message
        self._show_working_text()
        self._bar.setRange(0, 0)
        self._bar.show()

    def set_progress(self, message: str, current: int, total: int) -> None:
        """Show determinate progress for an operation with a known number of steps."""
        self._text = f"{message}: {current}/{total}"
        self._show_working_text()
        self._bar.setRange(0, max(total, 1))
        self._bar.setValue(min(current, total))
        self._bar.show()

    def finish(self, message: str = "") -> None:
        """Hide the bar and optionally leave a completion message."""
        self.set_message(message)

    def _show_working_text(self) -> None:
        """Show the operation with its time; the clock starts with the operation and runs through its phases."""
        if not self._clock.is_running:
            self._clock.start()
        self._show_text()
        self._label.show()

    def _show_text(self) -> None:
        self._label.setText(self._clock.line(self._text))
