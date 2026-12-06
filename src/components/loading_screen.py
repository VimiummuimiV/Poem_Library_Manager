"""The loading screen: a separate process, so its spinner keeps turning while the main process is busy building the window."""
import math
import multiprocessing
import sys
import time
from multiprocessing.connection import Connection

from PyQt6.QtCore import QRect, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QPainter, QPen
from PyQt6.QtWidgets import QApplication, QWidget

_CONTEXT = multiprocessing.get_context("spawn")  # never fork in a Qt app
_SPINNER_SIZE = 48
_LINE_WIDTH = 5
_FRAME_INTERVAL_MS = 16
_POLL_INTERVAL_MS = 10
_TURN_SECONDS = 1.4  # one turn of the arc
_BREATH_SECONDS = 1.6  # the arc grows and shrinks once in this time
_MINIMUM_SWEEP = 30  # degrees
_MAXIMUM_SWEEP = 270
_FULL_TURN = 360
_DEGREE_UNITS = 16  # Qt measures arc angles in sixteenths of a degree
_TRACK_ALPHA = 40


class _Spinner(QWidget):
    """A frameless window over the client area of the main window: the background color and a circular arc whose angle follows the clock."""

    def __init__(self, background: str, accent: str):
        super().__init__()
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool | Qt.WindowType.WindowDoesNotAcceptFocus,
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
        """Fill with the background and draw the arc."""
        painter = QPainter(self)
        painter.fillRect(self.rect(), self._background)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        elapsed = time.monotonic() - self._started_at
        breath = (1 - math.cos(2 * math.pi * elapsed / _BREATH_SECONDS)) / 2
        sweep = _MINIMUM_SWEEP + (_MAXIMUM_SWEEP - _MINIMUM_SWEEP) * breath
        start = -elapsed / _TURN_SECONDS * _FULL_TURN  # minus: clockwise
        square = QRectF(0, 0, _SPINNER_SIZE - _LINE_WIDTH, _SPINNER_SIZE - _LINE_WIDTH)
        square.moveCenter(QRectF(self.rect()).center())
        track = QColor(self._accent)
        track.setAlpha(_TRACK_ALPHA)
        painter.setPen(QPen(track, _LINE_WIDTH))
        painter.drawEllipse(square)
        arc_pen = QPen(self._accent, _LINE_WIDTH)
        arc_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(arc_pen)
        painter.drawArc(square, int(start * _DEGREE_UNITS), int(-sweep * _DEGREE_UNITS))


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
