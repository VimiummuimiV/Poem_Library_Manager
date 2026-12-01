"""A desk with poem sheets on it: scrolling and zoom of the view, the text keeps its font size."""
from PyQt6.QtCore import QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QPainter, QTransform
from PyQt6.QtWidgets import (
    QAbstractScrollArea, QGraphicsScene, QGraphicsView, QHBoxLayout, QLabel, QSlider, QToolButton, QVBoxLayout,
    QWidget,
)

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


class _SheetView(QGraphicsView):
    zoom_requested = pyqtSignal(int)

    def wheelEvent(self, event):
        """Ctrl + wheel zooms, the wheel alone scrolls the desk."""
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.zoom_requested.emit(_ZOOM_STEP if event.angleDelta().y() > 0 else -_ZOOM_STEP)
            event.accept()
            return
        QAbstractScrollArea.wheelEvent(self, event)


class SheetArea(QWidget):
    """Shows sheets one under another with a zoom panel at the bottom right."""

    def __init__(self, zoom_key: str, parent=None):
        super().__init__(parent)
        self._zoom_key = zoom_key
        self._sheets: dict[PoemSheet, object] = {}
        self._scene = QGraphicsScene(self)
        self._view = _SheetView(self._scene)
        self._view.setObjectName("sheetDesk")
        self._view.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        self._view.setRenderHints(
            QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing
            | QPainter.RenderHint.SmoothPixmapTransform
        )
        self.state_label = QLabel()
        self.state_label.setObjectName("mutedLabel")
        self.state_label.setWordWrap(True)
        fit_button = IconButton("line/expand-width-line.svg", "Масштаб по ширине")
        smaller_button = IconButton("line/subtract-line.svg", "Уменьшить (Ctrl + колесо)")
        larger_button = IconButton("line/add-line.svg", "Увеличить (Ctrl + колесо)")
        self._slider = QSlider(Qt.Orientation.Horizontal)
        self._slider.setRange(_MINIMUM_ZOOM, _MAXIMUM_ZOOM)
        self._slider.setFixedWidth(_SLIDER_WIDTH)
        self._percent_button = QToolButton()
        self._percent_button.setObjectName("zoomPercent")
        self._percent_button.setToolTip("Вернуть 100%")

        zoom_layout = QHBoxLayout()
        zoom_layout.addWidget(self.state_label, 1)
        for widget in (fit_button, smaller_button, self._slider, larger_button, self._percent_button):
            zoom_layout.addWidget(widget)
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.addWidget(self._view, 1)
        main_layout.addLayout(zoom_layout)

        self._slider.valueChanged.connect(self._apply_zoom)
        self._view.zoom_requested.connect(self._step_zoom)
        smaller_button.clicked.connect(lambda: self._step_zoom(-_ZOOM_STEP))
        larger_button.clicked.connect(lambda: self._step_zoom(_ZOOM_STEP))
        fit_button.clicked.connect(self.fit_width)
        self._percent_button.clicked.connect(lambda: self._slider.setValue(_DEFAULT_ZOOM))
        self._slider.setValue(ui_state.get(zoom_key, _DEFAULT_ZOOM))
        self._apply_zoom(self._slider.value())

    @property
    def zoom(self) -> int:
        """The zoom in percent."""
        return self._slider.value()

    def set_zoom(self, percent: int) -> None:
        """Change the zoom."""
        self._slider.setValue(percent)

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
        horizontal = self._view.horizontalScrollBar()
        horizontal.setValue((horizontal.minimum() + horizontal.maximum()) // 2)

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

    def _follow_cursor(self) -> None:
        for sheet in self._sheets:
            if sheet.body_edit is self.sender() and sheet.body_edit.hasFocus():
                self.reveal_cursor(sheet)

    def _step_zoom(self, step: int) -> None:
        self._slider.setValue(self._slider.value() + step)

    def _apply_zoom(self, percent: int) -> None:
        self._view.setTransform(QTransform.fromScale(percent / 100, percent / 100))
        self._percent_button.setText(f"{percent}%")
        ui_state.set(self._zoom_key, percent)

    def _arrange(self) -> None:
        top = 0
        for sheet, proxy in self._sheets.items():
            proxy.setPos(0, top)
            top += sheet.height() + _SHEET_GAP
        self._scene.setSceneRect(-_SHEET_GAP, -_SHEET_GAP, SHEET_WIDTH + 2 * _SHEET_GAP, top + _SHEET_GAP)
