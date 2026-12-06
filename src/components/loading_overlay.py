"""A loading screen over a whole window: the background of the theme and a circular spinner."""
import math
import time

from PyQt6.QtCore import QEvent, QEventLoop, QObject, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QPainter, QPen
from PyQt6.QtWidgets import QApplication, QWidget

from themes.theme import theme_manager

_SPINNER_SIZE = 48
_LINE_WIDTH = 5
_FRAME_INTERVAL_MS = 16
_TURN_SECONDS = 1.4  # one turn of the arc
_BREATH_SECONDS = 1.6  # the arc grows and shrinks once in this time
_MINIMUM_SWEEP = 30  # degrees
_MAXIMUM_SWEEP = 270
_FULL_TURN = 360
_DEGREE_UNITS = 16  # Qt measures arc angles in sixteenths of a degree
_TRACK_ALPHA = 40


def keep_turning() -> None:
    """Let the loading screen repaint between the heavy steps of building the window; the user's input waits."""
    QApplication.processEvents(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)


class LoadingOverlay(QWidget):
    """Covers its parent window and blocks the mouse until finish(); the angle follows the clock, so a stall never slows the turn."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self._started_at = time.monotonic()
        self._timer = QTimer(self)
        self._timer.setInterval(_FRAME_INTERVAL_MS)
        self._timer.timeout.connect(self.update)
        self.hide()
        parent.installEventFilter(self)
        theme_manager.theme_changed.connect(self.update)

    def start(self) -> None:
        """Cover the parent and start turning."""
        self._started_at = time.monotonic()
        self.setGeometry(self.parentWidget().rect())
        self.show()
        self.raise_()
        self._timer.start()

    def finish(self) -> None:
        """Uncover the parent and remove the overlay."""
        self._timer.stop()
        self.parentWidget().removeEventFilter(self)
        self.hide()
        self.deleteLater()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """Follow the size of the parent."""
        if event.type() == QEvent.Type.Resize:
            self.setGeometry(self.parentWidget().rect())
        return False

    def paintEvent(self, event):
        """Fill with the window color of the theme and draw the arc."""
        painter = QPainter(self)
        painter.fillRect(self.rect(), self.palette().window())
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        elapsed = time.monotonic() - self._started_at
        breath = (1 - math.cos(2 * math.pi * elapsed / _BREATH_SECONDS)) / 2
        sweep = _MINIMUM_SWEEP + (_MAXIMUM_SWEEP - _MINIMUM_SWEEP) * breath
        start = -elapsed / _TURN_SECONDS * _FULL_TURN  # minus: clockwise
        square = QRectF(0, 0, _SPINNER_SIZE - _LINE_WIDTH, _SPINNER_SIZE - _LINE_WIDTH)
        square.moveCenter(QRectF(self.rect()).center())
        color = QColor(theme_manager.tokens["accent"])
        track = QColor(color)
        track.setAlpha(_TRACK_ALPHA)
        painter.setPen(QPen(track, _LINE_WIDTH))
        painter.drawEllipse(square)
        arc_pen = QPen(color, _LINE_WIDTH)
        arc_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(arc_pen)
        painter.drawArc(square, int(start * _DEGREE_UNITS), int(-sweep * _DEGREE_UNITS))
