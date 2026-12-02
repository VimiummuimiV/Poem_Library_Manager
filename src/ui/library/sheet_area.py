"""A desk with poem sheets on it: scrolling and zoom of the view, the text keeps its font size."""
from PyQt6.QtCore import QPoint, QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QPainter, QTransform
from PyQt6.QtWidgets import (
    QAbstractScrollArea, QGraphicsScene, QGraphicsView, QHBoxLayout, QLabel, QSlider, QToolButton, QVBoxLayout,
    QWidget,
)

from components.auto_repeat import repeat_while_held
from components.auto_scroll import AutoScroller
from components.icon_button import IconButton
from core.state.ui_state import ui_state
from ui.library.poem_sheet import SHEET_WIDTH, PoemSheet

_SHEET_GAP = 24
_MINIMUM_ZOOM = 40
_MAXIMUM_ZOOM = 300
_DEFAULT_ZOOM = 100
_ZOOM_STEP = 10
_SLIDER_WIDTH = 140
_CURSOR_MARGIN = 40


def _between(value: float, first: float, second: float) -> float:
    return min(max(value, min(first, second)), max(first, second))


class _SheetView(QGraphicsView):
    zoom_requested = pyqtSignal(int, QPoint)

    def __init__(self, scene: QGraphicsScene):
        super().__init__(scene)
        self._pan_position: QPoint | None = None
        self._auto_scroller = AutoScroller(self)

    def mousePressEvent(self, event):
        """Shift + middle button grabs the desk anywhere, over a sheet too; the sheets never see it."""
        grabbed = event.button() == Qt.MouseButton.MiddleButton and event.modifiers() & Qt.KeyboardModifier.ShiftModifier
        if not grabbed:
            super().mousePressEvent(event)
            return
        self._pan_position = event.position().toPoint()
        self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
        event.accept()

    def mouseMoveEvent(self, event):
        """Drag the desk with the grabbed point."""
        if self._pan_position is None:
            super().mouseMoveEvent(event)
            return
        position = event.position().toPoint()
        shift = position - self._pan_position
        self._pan_position = position
        self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - shift.x())
        self.verticalScrollBar().setValue(self.verticalScrollBar().value() - shift.y())
        event.accept()

    def mouseReleaseEvent(self, event):
        """Let the desk go."""
        if self._pan_position is None or event.button() != Qt.MouseButton.MiddleButton:
            super().mouseReleaseEvent(event)
            return
        self._pan_position = None
        self.viewport().unsetCursor()
        event.accept()

    def wheelEvent(self, event):
        """Ctrl + wheel zooms around the pointer, the wheel alone scrolls the desk."""
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            direction = 1 if event.angleDelta().y() > 0 else -1
            self.zoom_requested.emit(direction, event.position().toPoint())
            event.accept()
            return
        QAbstractScrollArea.wheelEvent(self, event)


class SheetArea(QWidget):
    """Shows sheets one under another with a zoom panel at the bottom right."""

    def __init__(self, zoom_key: str, parent=None):
        super().__init__(parent)
        self._zoom_key = zoom_key
        self._sheets: dict[PoemSheet, object] = {}
        self._content = QRectF()
        # the viewport point that stays put while zooming, the middle when None
        self._anchor: QPoint | None = None
        self._scene = QGraphicsScene(self)
        self._view = _SheetView(self._scene)
        self._view.setObjectName("sheetDesk")
        self._view.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        self._view.setTransformationAnchor(QGraphicsView.ViewportAnchor.NoAnchor)
        self._view.setRenderHints(
            QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing
            | QPainter.RenderHint.SmoothPixmapTransform
        )
        self.state_label = QLabel()
        self.state_label.setObjectName("mutedLabel")
        self.state_label.setWordWrap(True)
        fit_button = IconButton("line/expand-width-line.svg", "Масштаб по ширине")
        smaller_button = IconButton("line/subtract-line.svg", "Уменьшить (Ctrl −, Ctrl + колесо)")
        larger_button = IconButton("line/add-line.svg", "Увеличить (Ctrl +, Ctrl + колесо)")
        repeat_while_held(smaller_button, larger_button)
        self._slider = QSlider(Qt.Orientation.Horizontal)
        self._slider.setRange(_MINIMUM_ZOOM, _MAXIMUM_ZOOM)
        self._slider.setFixedWidth(_SLIDER_WIDTH)
        self._percent_button = QToolButton()
        self._percent_button.setObjectName("zoomPercent")
        self._percent_button.setToolTip("Вернуть 100% (Ctrl 0)")

        zoom_layout = QHBoxLayout()
        zoom_layout.addWidget(self.state_label, 1)
        for widget in (fit_button, smaller_button, self._slider, larger_button, self._percent_button):
            zoom_layout.addWidget(widget)
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.addWidget(self._view, 1)
        main_layout.addLayout(zoom_layout)

        self._slider.valueChanged.connect(self._apply_zoom)
        self._view.zoom_requested.connect(self._zoom_at)
        smaller_button.clicked.connect(lambda: self.step_zoom(-1))
        larger_button.clicked.connect(lambda: self.step_zoom(1))
        fit_button.clicked.connect(self.fit_width)
        self._percent_button.clicked.connect(self.reset_zoom)
        self._slider.setValue(ui_state.get(zoom_key, _DEFAULT_ZOOM))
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
        self._slider.setValue(_DEFAULT_ZOOM)

    @property
    def sheets(self) -> list[PoemSheet]:
        """The sheets from top to bottom."""
        return list(self._sheets)

    def add_sheet(self, sheet: PoemSheet) -> None:
        """Put a sheet under the others."""
        self._sheets[sheet] = self._scene.addWidget(sheet)
        sheet.resized.connect(self._arrange)
        sheet.body_edit.cursorPositionChanged.connect(self._follow_cursor)
        self._arrange()

    def remove_sheet(self, sheet: PoemSheet) -> None:
        """Take a sheet off the desk and destroy it."""
        proxy = self._sheets.pop(sheet)
        sheet.clear()
        self._scene.removeItem(proxy)
        proxy.deleteLater()
        self._arrange()

    def show_sheet(self, sheet: PoemSheet) -> None:
        """Scroll to the top of a sheet."""
        position = self._sheets[sheet].pos()
        height = self._view.viewport().height() / self._view.transform().m22()
        self._view.ensureVisible(QRectF(position.x() + SHEET_WIDTH / 2, position.y(), 1, height), 0, 0)
        self._center_horizontally()

    def focus_line(self, sheet: PoemSheet, number: int) -> None:
        """Put the keyboard into a sheet and select a line of it."""
        self._view.setFocus()
        self._scene.setFocusItem(self._sheets[sheet])
        sheet.go_to_line(number)
        self.reveal_cursor(sheet)

    def reveal_cursor(self, sheet: PoemSheet) -> None:
        """Scroll so that the text cursor of a sheet is visible."""
        edit = sheet.body_edit
        rectangle = edit.cursorRect()
        top_left = edit.viewport().mapTo(sheet, rectangle.topLeft())
        scene_rectangle = self._sheets[sheet].mapRectToScene(QRectF(top_left.x(), top_left.y(), 1, rectangle.height()))
        self._view.ensureVisible(scene_rectangle, _CURSOR_MARGIN, _CURSOR_MARGIN)

    def fit_width(self) -> None:
        """Zoom so that the sheet fills the width of the view."""
        available = self._view.viewport().width() - 2 * _SHEET_GAP
        self._slider.setValue(int(100 * available / SHEET_WIDTH))
        self._center_horizontally()

    def _follow_cursor(self) -> None:
        for sheet in self._sheets:
            if sheet.body_edit is self.sender() and sheet.body_edit.hasFocus():
                self.reveal_cursor(sheet)

    def _zoom_at(self, direction: int, position: QPoint) -> None:
        self._anchor = position
        self.step_zoom(direction)
        self._anchor = None

    def _apply_zoom(self, percent: int) -> None:
        scale = percent / 100
        viewport = self._view.viewport()
        middle = QPointF(viewport.width() / 2, viewport.height() / 2)
        anchor = QPointF(self._anchor) if self._anchor is not None else middle
        anchored = self._view.mapToScene(anchor.toPoint())
        self._view.setTransform(QTransform.fromScale(scale, scale))
        self._percent_button.setText(f"{percent}%")
        ui_state.set(self._zoom_key, percent)
        if self._content.isNull():
            return
        # keep the anchored scene point under the same pixel, but never push the sheets out of sight
        width, height = viewport.width() / scale, viewport.height() / scale
        center = anchored + (middle - anchor) / scale
        center = QPointF(
            _between(center.x(), self._content.left() + width / 2, self._content.right() - width / 2),
            _between(center.y(), self._content.top() + height / 2, self._content.bottom() - height / 2),
        )
        window = QRectF(center.x() - width / 2, center.y() - height / 2, width, height)
        self._scene.setSceneRect(self._content.united(window))
        self._view.centerOn(center)

    def _center_horizontally(self) -> None:
        self._scene.setSceneRect(self._content)
        visible = self._view.mapToScene(self._view.viewport().rect().center())
        self._view.centerOn(self._content.center().x(), visible.y())

    def _arrange(self) -> None:
        top = 0
        for sheet, proxy in self._sheets.items():
            proxy.setPos(0, top)
            top += sheet.height() + _SHEET_GAP
        self._content = QRectF(-_SHEET_GAP, -_SHEET_GAP, SHEET_WIDTH + 2 * _SHEET_GAP, top + _SHEET_GAP)
        # keep the sideways position chosen by zooming while the sheets grow
        current = self._scene.sceneRect()
        rectangle = QRectF(self._content)
        if not current.isNull():
            rectangle.setLeft(min(current.left(), rectangle.left()))
            rectangle.setRight(max(current.right(), rectangle.right()))
        self._scene.setSceneRect(rectangle)
