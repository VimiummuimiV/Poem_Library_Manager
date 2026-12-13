"""A desk with pages on it: items in a row or in rows, zoom by the panel at the bottom right, the wheel and the middle
button; shared by the sheets of poems and the print preview.
"""

from PyQt6.QtCore import QEvent, QPoint, QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QPainter, QTransform
from PyQt6.QtWidgets import (
    QAbstractScrollArea,
    QGraphicsItem,
    QGraphicsScene,
    QGraphicsView,
    QHBoxLayout,
    QScrollBar,
    QSlider,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from components.auto_repeat import repeat_while_held
from components.auto_scroll import AutoScroller
from components.icon_button import IconButton
from core.state.ui_state import ui_state

DESK_GAP = 24
DEFAULT_ZOOM = 100
_MINIMUM_ZOOM = 40
_MAXIMUM_ZOOM = 500 
_ZOOM_STEP = 10
_SLIDER_WIDTH = 140
_SCROLL_LINES = 3
_PAN = "pan"
_ZOOM = "zoom"
_DRAG_MODIFIERS = Qt.KeyboardModifier.ShiftModifier | Qt.KeyboardModifier.ControlModifier
_DRAG_CURSORS = {_PAN: Qt.CursorShape.ClosedHandCursor, _ZOOM: Qt.CursorShape.SizeVerCursor}
_ZOOM_DRAG_DISTANCE = 24  # pixels of the drag for one zoom step


def _between(value: float, first: float, second: float) -> float:
    return min(max(value, min(first, second)), max(first, second))


class _DeskView(QGraphicsView):
    zoom_requested = pyqtSignal(int, QPoint)
    viewport_resized = pyqtSignal()

    def __init__(self, scene: QGraphicsScene):
        super().__init__(scene)
        self._drag_mode = ""  # _PAN or _ZOOM while the middle button is held with a modifier key
        self._drag_position = QPoint()
        self._zoom_anchor = QPoint()
        self._zoom_distance = 0
        self._auto_scroller = AutoScroller(self)

    def mousePressEvent(self, event):
        """Shift + middle button drags the desk, Ctrl + middle button zooms; anywhere, over a sheet too."""
        modifiers = event.modifiers()
        if event.button() != Qt.MouseButton.MiddleButton or not modifiers & _DRAG_MODIFIERS:
            super().mousePressEvent(event)
            return
        self._drag_mode = _ZOOM if modifiers & Qt.KeyboardModifier.ControlModifier else _PAN
        self._drag_position = self._zoom_anchor = event.position().toPoint()
        self._zoom_distance = 0
        self.viewport().setCursor(_DRAG_CURSORS[self._drag_mode])
        event.accept()

    def mouseMoveEvent(self, event):
        """Move the desk with the pointer, or zoom by the distance it went up or down."""
        if not self._drag_mode:
            super().mouseMoveEvent(event)
            return
        position = event.position().toPoint()
        shift = position - self._drag_position
        self._drag_position = position
        if self._drag_mode == _PAN:
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - shift.x())
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - shift.y())
        else:
            self._zoom_distance -= shift.y()
            steps = int(self._zoom_distance / _ZOOM_DRAG_DISTANCE)
            if steps:
                self._zoom_distance -= steps * _ZOOM_DRAG_DISTANCE
                for _ in range(abs(steps)):
                    self.zoom_requested.emit(1 if steps > 0 else -1, self._zoom_anchor)
        event.accept()

    def mouseReleaseEvent(self, event):
        """Let the desk go."""
        if not self._drag_mode or event.button() != Qt.MouseButton.MiddleButton:
            super().mouseReleaseEvent(event)
            return
        self._drag_mode = ""
        self.viewport().unsetCursor()
        event.accept()

    def viewportEvent(self, event):
        """Tell the desk when the visible width changes, a scroll bar appearing included."""
        handled = super().viewportEvent(event)
        if event.type() == QEvent.Type.Resize:
            self.viewport_resized.emit()
        return handled

    def wheelEvent(self, event):
        """Ctrl + wheel zooms around the pointer, the wheel alone scrolls the desk."""
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            direction = 1 if event.angleDelta().y() > 0 else -1
            self.zoom_requested.emit(direction, event.position().toPoint())
            event.accept()
            return
        QAbstractScrollArea.wheelEvent(self, event)


class ZoomDesk(QWidget):
    """Base of a desk: a subclass puts items on `scene`, says their sizes and calls start_zoom at the end of its
    __init__. A zoom key keeps the zoom between runs.
    """

    zoom_changed = pyqtSignal(int)

    def __init__(self, zoom_key: str | None = None, minimum_zoom: int = _MINIMUM_ZOOM, parent=None):
        super().__init__(parent)
        self._zoom_key = zoom_key
        self._content = QRectF()
        self._room = 0.0  # the width in scene units that a row of items may take
        # the viewport point that stays put while zooming, the middle when None
        self._anchor: QPoint | None = None
        self.scene = QGraphicsScene(self)
        self.view = _DeskView(self.scene)
        self.view.setObjectName("sheetDesk")
        self.view.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        self.view.setTransformationAnchor(QGraphicsView.ViewportAnchor.NoAnchor)
        self.view.setRenderHints(
            QPainter.RenderHint.Antialiasing
            | QPainter.RenderHint.TextAntialiasing
            | QPainter.RenderHint.SmoothPixmapTransform
        )
        self.fit_button = IconButton("fill/expand-width-fill.svg", "Масштаб по ширине (Ctrl 9)")
        smaller_button = IconButton("fill/subtract-fill.svg", "Уменьшить (Ctrl −, Ctrl + колесо)")
        larger_button = IconButton("fill/add-fill.svg", "Увеличить (Ctrl +, Ctrl + колесо)")
        repeat_while_held(smaller_button, larger_button)
        self._slider = QSlider(Qt.Orientation.Horizontal)
        self._slider.setRange(minimum_zoom, _MAXIMUM_ZOOM)
        self._slider.setFixedWidth(_SLIDER_WIDTH)
        self._percent_button = QToolButton()
        self._percent_button.setObjectName("zoomPercent")
        self._percent_button.setToolTip("Вернуть 100% (Ctrl 0)")

        self.zoom_layout = QHBoxLayout()
        for widget in (self.fit_button, smaller_button, self._slider, larger_button, self._percent_button):
            self.zoom_layout.addWidget(widget)
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.addWidget(self.view, 1)
        main_layout.addLayout(self.zoom_layout)

        self._slider.valueChanged.connect(self._apply_zoom)
        self.view.zoom_requested.connect(self._zoom_at)
        self.view.viewport_resized.connect(self.on_viewport_resized)
        smaller_button.clicked.connect(lambda: self.step_zoom(-1))
        larger_button.clicked.connect(lambda: self.step_zoom(1))
        self.fit_button.clicked.connect(self.fit_width)
        self._percent_button.clicked.connect(self.reset_zoom)

    def page_width(self) -> float:
        """The width in scene units of the page that fit_width fills the view with."""
        raise NotImplementedError

    def placed_items(self) -> list[tuple[QGraphicsItem, float, float]]:
        """The items in their order, each with its width and height."""
        raise NotImplementedError

    def row_room(self) -> float:
        """The width a row may take: what the view shows at this zoom, at least one page."""
        return max(self.page_width(), self.view.viewport().width() / self.view.transform().m22() - 2 * DESK_GAP)

    def set_room(self, room: float) -> None:
        """Prepare the items for rows of this width, before they are placed."""

    def start_zoom(self, percent: int) -> None:
        """Show the first zoom."""
        self._slider.setValue(percent)
        self._apply_zoom(self._slider.value())

    @property
    def zoom(self) -> int:
        """The zoom in percent."""
        return self._slider.value()

    def set_zoom(self, percent: int) -> None:
        """Change the zoom."""
        self._slider.setValue(percent)

    def step_zoom(self, direction: int) -> None:
        """Zoom one step in (1) or out (-1)."""
        self._slider.setValue(self._slider.value() + direction * _ZOOM_STEP)

    def reset_zoom(self) -> None:
        """Return to 100%."""
        self._slider.setValue(DEFAULT_ZOOM)

    def fit_width(self) -> None:
        """Zoom so that a page fills the width of the view."""
        available = self.view.viewport().width() - 2 * DESK_GAP
        self._slider.setValue(int(100 * available / self.page_width()))
        self.center_horizontally()

    def link_zoom(self, other: "ZoomDesk") -> None:
        """Keep the zoom of this desk and another one the same, whichever is zoomed."""
        self.zoom_changed.connect(other.set_zoom)
        other.zoom_changed.connect(self.set_zoom)

    def scroll_bars(self) -> tuple[QScrollBar, QScrollBar]:
        """The horizontal and the vertical scroll bar of the desk, for keeping two desks side by side at the same place."""
        return self.view.horizontalScrollBar(), self.view.verticalScrollBar()

    def focus_desk(self) -> None:
        """Give the keyboard to the desk, so that the arrows and Page Up / Down scroll it."""
        self.view.setFocus()

    def scroll_lines(self, direction: int) -> None:
        """Scroll a few lines down (1) or up (-1)."""
        scroll_bar = self.view.verticalScrollBar()
        scroll_bar.setValue(scroll_bar.value() + direction * _SCROLL_LINES * scroll_bar.singleStep())

    def fit_row(self) -> bool:
        """Lay the rows out for what the view shows now; True when the items took other places."""
        before = self._content.size()
        self._room = self.row_room()
        self.set_room(self._room)
        self.arrange()  # a wider or narrower row moves items that kept their size
        return self._content.size() != before

    def arrange(self) -> None:
        """Place the items in rows and give the scene their bounds."""
        left = top = row_height = right = 0
        for item, width, height in self.placed_items():
            if left and left + width > self._room:  # the row is full: the next item starts a new one
                left, top, row_height = 0, top + row_height + DESK_GAP, 0
            item.setPos(left, top)
            right = max(right, left + width)
            left += width + DESK_GAP
            row_height = max(row_height, height)
        self._content = QRectF(-DESK_GAP, -DESK_GAP, right + 2 * DESK_GAP, top + row_height + 2 * DESK_GAP)
        # keep the sideways position chosen by zooming while the items grow
        if self._fits_width():
            self.center_horizontally()
            return
        current = self.scene.sceneRect()
        rectangle = QRectF(self._content)
        if not current.isNull():
            rectangle.setLeft(min(current.left(), rectangle.left()))
            rectangle.setRight(max(current.right(), rectangle.right()))
        self.scene.setSceneRect(rectangle)

    def on_viewport_resized(self) -> None:
        """Refill the rows when the visible width changes."""
        if self.fit_row() or self._fits_width():
            self.center_horizontally()

    def center_horizontally(self) -> None:
        """Put the middle of the items into the middle of the view."""
        rectangle = QRectF(self._content)
        if self._fits_width():
            rectangle.setWidth(rectangle.width() + self._scroll_bar_room())
        self.scene.setSceneRect(rectangle)
        visible = self.view.mapToScene(self.view.viewport().rect().center())
        self.view.centerOn(self._content.center().x(), visible.y())

    def _zoom_at(self, direction: int, position: QPoint) -> None:
        self._anchor = position
        self.step_zoom(direction)
        self._anchor = None

    def _apply_zoom(self, percent: int) -> None:
        scale = percent / 100
        viewport = self.view.viewport()
        middle = QPointF(viewport.width() / 2, viewport.height() / 2)
        anchor = QPointF(self._anchor) if self._anchor is not None else middle
        anchored = self.view.mapToScene(anchor.toPoint())
        self.view.setTransform(QTransform.fromScale(scale, scale))
        self.fit_row()
        self._percent_button.setText(f"{percent}%")
        if self._zoom_key is not None:
            ui_state.set(self._zoom_key, percent)
        self.zoom_changed.emit(percent)
        if self._content.isNull():
            return
        # keep the anchored scene point under the same pixel, but never push the items out of sight
        width, height = viewport.width() / scale, viewport.height() / scale
        center = anchored + (middle - anchor) / scale
        center = QPointF(
            _between(center.x(), self._content.left() + width / 2, self._content.right() - width / 2),
            _between(center.y(), self._content.top() + height / 2, self._content.bottom() - height / 2),
        )
        window = QRectF(center.x() - width / 2, center.y() - height / 2, width, height)
        if self._fits_width():  # nothing to scroll sideways: Qt centers the items
            window.setX(self._content.left())
            window.setWidth(self._content.width() + self._scroll_bar_room())
        self.scene.setSceneRect(self._content.united(window))
        self.view.centerOn(center)

    def _fits_width(self) -> bool:
        """True while the items are not wider than the view."""
        return self._content.width() <= self.view.viewport().width() / self.view.transform().m22()

    def _scroll_bar_room(self) -> float:
        """The width in scene units that the vertical scroll bar takes: Qt centers a narrow scene without it."""
        return (self.view.maximumViewportSize().width() - self.view.viewport().width()) / self.view.transform().m22()
