"""Delayed calls that die with their owner."""
from PyQt6.QtCore import QObject, QTimer


def run_after_delay(owner: QObject, delay_ms: int, callback) -> None:
    """Call callback after delay_ms unless the owner is destroyed first."""
    timer = QTimer(owner)
    timer.setSingleShot(True)
    timer.timeout.connect(callback)
    timer.timeout.connect(timer.deleteLater)
    timer.start(delay_ms)
