"""Elapsed time of a long task: a readable duration and a clock that ticks while the task runs."""

import time
from collections.abc import Callable

from PyQt6.QtCore import QObject, Qt, QTimer, pyqtSignal

_TICK_MS = 1000
_SECONDS_PER_MINUTE = 60
_SECONDS_PER_HOUR = 3600
_DETAIL_SEPARATOR = " · "


def humanize_duration(total_seconds: float) -> str:
    """Seconds under a minute, minutes with seconds under an hour, then hours with minutes: `45 с`, `2 мин 5 с`, `1 ч 3 мин`."""
    hours, rest = divmod(int(total_seconds), _SECONDS_PER_HOUR)
    minutes, seconds = divmod(rest, _SECONDS_PER_MINUTE)
    if hours:
        return f"{hours} ч {minutes} мин" if minutes else f"{hours} ч"
    if minutes:
        return f"{minutes} мин {seconds} с" if seconds else f"{minutes} мин"
    return f"{seconds} с"


class ElapsedClock(QObject):
    """Time since a task started; `ticked` fires every second so a label shows the time even while no progress arrives."""

    ticked = pyqtSignal()

    def __init__(self, parent: QObject):
        super().__init__(parent)
        self._started_at = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(_TICK_MS)
        self._timer.setTimerType(
            Qt.TimerType.PreciseTimer
        )  # a coarse tick may come early and show the old second again
        self._timer.timeout.connect(self.ticked)

    @property
    def started_at(self) -> float:
        """Monotonic start time, to let another clock follow the same task."""
        return self._started_at

    @property
    def is_running(self) -> bool:
        """True between start and stop."""
        return self._timer.isActive()

    def start(self, started_at: float | None = None) -> None:
        """Count from now, or from an earlier start of the same task."""
        self._started_at = time.monotonic() if started_at is None else started_at
        self._timer.start()

    def stop(self) -> None:
        """Stop the ticks; the text still tells the time since the start."""
        self._timer.stop()

    def text(self) -> str:
        """Return the time since the start as a readable duration."""
        return humanize_duration(time.monotonic() - self._started_at)

    def line(self, detail: str) -> str:
        """A status text followed by the elapsed time."""
        return f"{detail}{_DETAIL_SEPARATOR}{self.text()}"

    def show_in(self, set_text: Callable[[str], None], detail: str) -> None:
        """Start counting and keep set_text showing the detail with the elapsed time, every second."""
        self.ticked.connect(lambda: set_text(self.line(detail)))
        set_text(self.line(detail))
        self.start()
