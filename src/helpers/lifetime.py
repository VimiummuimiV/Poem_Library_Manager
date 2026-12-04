"""Qt objects that may already be destroyed: a check for it, and delayed calls that die with the widget they touch."""

from typing import Callable

from PyQt6 import sip
from PyQt6.QtCore import QObject, QTimer


def is_alive(widget) -> bool:
    """False for None and for a wrapper whose C++ object was deleted (a child of a destroyed window, a deleteLater widget)."""
    return widget is not None and not sip.isdeleted(widget)


def run_after_delay(owner: QObject, delay_ms: int, callback: Callable[[], None]) -> None:
    """Run callback after delay_ms on the main thread; skipped when owner is destroyed first."""
    timer = QTimer(owner)
    timer.setSingleShot(True)
    timer.timeout.connect(callback)
    timer.timeout.connect(timer.deleteLater)
    timer.start(delay_ms)
