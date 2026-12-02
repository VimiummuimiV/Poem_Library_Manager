"""Middle-button auto scrolling of a scroll area: the farther the pointer from the start, the faster it goes."""
import math

from PyQt6.QtCore import QEvent, QObject, QPoint, Qt, QTimer
from PyQt6.QtGui import QColor, QCursor, QPainter, QPen, QPolygon
from PyQt6.QtWidgets import QAbstractScrollArea, QApplication, QWidget

from themes.theme import theme_manager

_DEAD_ZONE = 50
_SPEED = 20.0
_MAXIMUM_SPEED = 200
_SPEED_POWER = 1.5
_TIMER_INTERVAL = 16
_INDICATOR_SIZE = (60, 80)
_CIRCLE_RADIUS = 10
_ARROW_TIP = 25
_ARROW_BASE = 17
_ARROW_HALF_WIDTH = 6
_BACKGROUND_ALPHA = 160


class _ScrollIndicator(QWidget):
    """The small circle with two arrows shown at the start point."""

    def __init__(self):
        super().__init__()
        self.setWindowFlags(Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setFixedSize(*_INDICATOR_SIZE)
        self._direction = 0

    def set_direction(self, direction: int) -> None:
        """Highlight the arrow of the scrolling direction: -1 up, 1 down, 0 none."""
        if direction != self._direction:
            self._direction = direction
            self.update()

    def paintEvent(self, event):
        """Draw the circle and both arrows."""
        tokens = theme_manager.tokens
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        background = QColor(tokens["card_bg"])
        background.setAlpha(_BACKGROUND_ALPHA)
        center = QPoint(self.width() // 2, self.height() // 2)
        painter.setPen(QPen(QColor(tokens["icon"]), 2))
        painter.setBrush(background)
        painter.drawEllipse(center, _CIRCLE_RADIUS, _CIRCLE_RADIUS)
        for direction in (-1, 1):
            color = QColor(tokens["accent" if direction == self._direction else "icon_disabled"])
            painter.setPen(QPen(color, 2))
            painter.setBrush(color)
            painter.drawPolygon(QPolygon([
                center + QPoint(0, direction * _ARROW_TIP),
                center + QPoint(-_ARROW_HALF_WIDTH, direction * _ARROW_BASE),
                center + QPoint(_ARROW_HALF_WIDTH, direction * _ARROW_BASE),
            ]))


class AutoScroller(QObject):
    """Middle button on a scroll area: hold it and move the pointer, or click once, move and click again (Esc stops)."""

    def __init__(self, area: QAbstractScrollArea):
        super().__init__(area)
        self._area = area
        self._viewport = area.viewport()
        self._center_y = 0
        self._scrolling = False
        self._toggled = False  # a click left the scrolling on until the next click
        self._indicator: _ScrollIndicator | None = None
        self._timer = QTimer(self)
        self._timer.setInterval(_TIMER_INTERVAL)
        self._timer.timeout.connect(self._scroll_step)
        self._viewport.installEventFilter(self)

    def eventFilter(self, watched, event):
        """Start on a plain middle press, keep the pointer events while scrolling, stop on a click or Esc."""
        kind = event.type()
        if self._toggled and (
            kind == QEvent.Type.MouseButtonPress
            or (kind == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Escape)
        ):
            self._stop()
            return True
        if watched is not self._viewport:
            return False
        if kind == QEvent.Type.MouseButtonPress and self._is_start(event):
            self._start(event.globalPosition().toPoint())
            return True
        if kind == QEvent.Type.MouseMove and self._scrolling:
            return True
        if kind == QEvent.Type.MouseButtonRelease and self._scrolling and event.button() == Qt.MouseButton.MiddleButton:
            self._finish_hold()
            return True
        return False

    def _is_start(self, event) -> bool:
        """A middle press without a modifier key on an area that has something to scroll."""
        return (
            event.button() == Qt.MouseButton.MiddleButton
            and event.modifiers() == Qt.KeyboardModifier.NoModifier
            and self._area.verticalScrollBar().maximum() > 0
        )

    def _start(self, position: QPoint) -> None:
        self._scrolling = True
        self._center_y = position.y()
        self._indicator = _ScrollIndicator()
        self._indicator.move(position - QPoint(self._indicator.width() // 2, self._indicator.height() // 2))
        self._indicator.show()
        QApplication.setOverrideCursor(Qt.CursorShape.SizeVerCursor)
        self._timer.start()

    def _offset(self) -> int:
        return QCursor.pos().y() - self._center_y

    def _finish_hold(self) -> None:
        """Button released: a drag stops the scrolling, a click at the start keeps it until the next click."""
        if abs(self._offset()) > _DEAD_ZONE:
            self._stop()
            return
        self._toggled = True
        QApplication.instance().installEventFilter(self)

    def _stop(self) -> None:
        if not self._scrolling:
            return
        self._scrolling = False
        if self._toggled:
            self._toggled = False
            QApplication.instance().removeEventFilter(self)
        self._timer.stop()
        QApplication.restoreOverrideCursor()
        self._indicator.deleteLater()
        self._indicator = None

    def _scroll_step(self) -> None:
        """Move the scrollbar by the speed that the distance from the start asks for."""
        if not self._area.isVisible():
            self._stop()
            return
        # polled: a child under the press can keep the release event to itself
        if not self._toggled and not QApplication.mouseButtons() & Qt.MouseButton.MiddleButton:
            self._finish_hold()
            return
        offset = self._offset()
        ratio = offset / _DEAD_ZONE
        if abs(ratio) <= 1:
            self._indicator.set_direction(0)
            return
        self._indicator.set_direction(1 if offset > 0 else -1)
        speed = math.copysign(abs(ratio) ** _SPEED_POWER - 1, ratio) * _SPEED
        speed = max(-_MAXIMUM_SPEED, min(_MAXIMUM_SPEED, speed))
        scrollbar = self._area.verticalScrollBar()
        scrollbar.setValue(scrollbar.value() + int(speed))
