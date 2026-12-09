"""The loading screen: a separate process, so its spinner keeps turning while the main process is busy building the window."""

import math
import multiprocessing
import sys
import time
from multiprocessing.connection import Connection

from PyQt6.QtCore import QPointF, QRect, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QApplication, QWidget

_CONTEXT = multiprocessing.get_context("spawn")  # never fork in a Qt app
_SPINNER_SIZE = 104
_LINE_WIDTH = 7
_FRAME_INTERVAL_MS = 16
_POLL_INTERVAL_MS = 10
_TURN_SECONDS = 1.0  # one turn of the arc
_SWEEP = 100  # degrees, the length of the arc
_WAVE_COUNT = 6  # waves around the ring; a whole number, so the ring closes
_WAVE_AMPLITUDE = 4  # pixels
_STEP_DEGREES = 2  # the ring is drawn as a polyline with this angular step
_FULL_TURN = 360
_TRACK_ALPHA = 40


class _Spinner(QWidget):
    """A frameless window over the client area of the main window: the background color and an arc running at a
    constant speed along a wavy ring, its angle follows the clock.
    """

    def __init__(self, background: str, accent: str):
        super().__init__()
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self._background = QColor(background)
        self._accent = QColor(accent)
        self._started_at = time.monotonic()
        timer = QTimer(self)
        timer.setInterval(_FRAME_INTERVAL_MS)
        timer.timeout.connect(self.update)
        timer.start()

    def cover(self, rect: tuple[int, int, int, int]) -> None:
        """Show the spinner over the given rectangle of the screen."""
        self.setGeometry(*rect)
        self.show()

    def paintEvent(self, event):
        """Fill with the background, draw the wavy ring and the arc on it."""
        painter = QPainter(self)
        painter.fillRect(self.rect(), self._background)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        center = QRectF(self.rect()).center()
        radius = (_SPINNER_SIZE - _LINE_WIDTH) / 2 - _WAVE_AMPLITUDE
        start = -(time.monotonic() - self._started_at) / _TURN_SECONDS * _FULL_TURN  # minus: clockwise
        track = QColor(self._accent)
        track.setAlpha(_TRACK_ALPHA)
        painter.setPen(self._pen(track))
        painter.drawPath(_wavy_path(center, radius, 0, _FULL_TURN))
        painter.setPen(self._pen(self._accent))
        painter.drawPath(_wavy_path(center, radius, start, -_SWEEP))

    def _pen(self, color: QColor) -> QPen:
        pen = QPen(color, _LINE_WIDTH)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        return pen


def _wavy_path(center: QPointF, radius: float, start: float, sweep: float) -> QPainterPath:
    """A piece of the wavy ring from the start angle over the sweep (degrees, counterclockwise positive)."""
    path = QPainterPath()
    steps = max(1, round(abs(sweep) / _STEP_DEGREES))
    for step in range(steps + 1):
        angle = math.radians(start + sweep * step / steps)
        distance = radius + _WAVE_AMPLITUDE * math.sin(_WAVE_COUNT * angle)
        point = QPointF(center.x() + distance * math.cos(angle), center.y() - distance * math.sin(angle))
        path.moveTo(point) if step == 0 else path.lineTo(point)
    return path


def _run(connection: Connection, background: str, accent: str) -> None:
    """Process body: wait hidden, cover the rectangle that arrives, quit on None or when the main process is gone."""
    application = QApplication(sys.argv[:1])
    spinner = _Spinner(background, accent)

    def poll() -> None:
        try:
            while connection.poll():
                rect = connection.recv()
                if rect is None:
                    application.quit()
                    return
                spinner.cover(rect)
        except EOFError:
            application.quit()

    poll_timer = QTimer()
    poll_timer.setInterval(_POLL_INTERVAL_MS)
    poll_timer.timeout.connect(poll)
    poll_timer.start()
    application.exec()


class LoadingScreen:
    """The loading screen process: started early and hidden, it covers the main window the moment the window shows."""

    def __init__(self):
        self._connection: Connection | None = None

    def start(self, background: str, accent: str) -> None:
        """Start the process; it shows nothing until cover()."""
        self._connection, remote = _CONTEXT.Pipe()
        _CONTEXT.Process(target=_run, args=(remote, background, accent), daemon=True).start()
        remote.close()

    def cover(self, area: QRect) -> None:
        """Show the screen over the client area of the main window."""
        self._connection.send(area.getRect())

    def finish(self) -> None:
        """Close the screen."""
        self._connection.send(None)
