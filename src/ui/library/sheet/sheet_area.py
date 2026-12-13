"""A desk with poem sheets on it: scrolling and zoom of the view, the text keeps its font size."""

from PyQt6.QtCore import QEvent, QObject, QPoint, QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QPainter, QTransform
from PyQt6.QtWidgets import (
    QAbstractScrollArea,
    QGraphicsScene,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QScrollBar,
    QSlider,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from components.auto_repeat import repeat_while_held
from components.badge_button import BadgeButton
from components.auto_scroll import AutoScroller
from components.icon_button import IconButton
from core.state.ui_state import ui_state
from core.text.poem_text import PROOFING
from ui.library.sheet.poem_sheet import PoemSheet, page_pixels
from ui.library.sheet.sheet_paper import PAGE_GAP

_SHEET_GAP = 24
_MINIMUM_ZOOM = 40
_MAXIMUM_ZOOM = 300
_DEFAULT_ZOOM = 100
_ZOOM_STEP = 10
_SLIDER_WIDTH = 140
_CURSOR_MARGIN = 40
_SCROLL_LINES = 3
_PAN = "pan"
_ZOOM = "zoom"
_DRAG_MODIFIERS = Qt.KeyboardModifier.ShiftModifier | Qt.KeyboardModifier.ControlModifier
_DRAG_CURSORS = {_PAN: Qt.CursorShape.ClosedHandCursor, _ZOOM: Qt.CursorShape.SizeVerCursor}
_ZOOM_DRAG_DISTANCE = 24  # pixels of the drag for one zoom step
_FLOW_KEY = "pages_in_rows"
_ROWS_BUTTON = ("fill/pages-row-fill.svg", "Листы в ряд по ширине. Нажмите, чтобы друг под другом (Ctrl 8)")
_COLUMN_BUTTON = ("fill/pages-column-fill.svg", "Листы друг под другом. Нажмите, чтобы в ряд по ширине (Ctrl 8)")


def _between(value: float, first: float, second: float) -> float:
    return min(max(value, min(first, second)), max(first, second))


class _SheetFlow(QObject):
    """How every desk lays out its pages: one under another, or in rows as many as the width holds."""

    changed = pyqtSignal()

    @property
    def in_rows(self) -> bool:
        """True while the pages stand in rows."""
        return ui_state.get(_FLOW_KEY, False)

    def toggle(self) -> None:
        """Switch every desk to the other flow."""
        ui_state.set(_FLOW_KEY, not self.in_rows)
        self.changed.emit()


_flow = _SheetFlow()


class _SheetView(QGraphicsView):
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


class SheetArea(QWidget):
    """Shows sheets one under another, or in rows as many as fit, with a zoom panel at the bottom right."""

    zoom_changed = pyqtSignal(int)

    def __init__(self, zoom_key: str, parent=None):
        super().__init__(parent)
        self._zoom_key = zoom_key
        self._sheets: dict[PoemSheet, object] = {}
        self._content = QRectF()
        self._room = page_pixels()[0]  # the width in scene units that a row of pages may take
        self._columns = 1
        # the viewport point that stays put while zooming, the middle when None
        self._anchor: QPoint | None = None
        self._scene = QGraphicsScene(self)
        self._view = _SheetView(self._scene)
        self._view.setObjectName("sheetDesk")
        self._view.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        self._view.setTransformationAnchor(QGraphicsView.ViewportAnchor.NoAnchor)
        self._view.setRenderHints(
            QPainter.RenderHint.Antialiasing
            | QPainter.RenderHint.TextAntialiasing
            | QPainter.RenderHint.SmoothPixmapTransform
        )
        self.state_label = QLabel()
        self.state_label.setObjectName("mutedLabel")
        self.state_label.setWordWrap(True)
        self.selection_label = QLabel()
        self.selection_label.setObjectName("mutedLabel")
        self.statistics_label = QLabel()
        self.statistics_label.setObjectName("mutedLabel")
        self.statistics_label.hide()
        self.language_label = QLabel()
        self.language_label.setObjectName("mutedLabel")
        self.error_badge = BadgeButton(
            "line/error-warning-line.svg", "Ошибок: {count}. Проверить орфографию (F7)", "errorBadge", "spelling_error"
        )
        self._flow_button = IconButton(*_COLUMN_BUTTON)
        fit_button = IconButton("fill/expand-width-fill.svg", "Масштаб по ширине (Ctrl 9)")
        smaller_button = IconButton("fill/subtract-fill.svg", "Уменьшить (Ctrl −, Ctrl + колесо)")
        larger_button = IconButton("fill/add-fill.svg", "Увеличить (Ctrl +, Ctrl + колесо)")
        repeat_while_held(smaller_button, larger_button)
        self._slider = QSlider(Qt.Orientation.Horizontal)
        self._slider.setRange(_MINIMUM_ZOOM, _MAXIMUM_ZOOM)
        self._slider.setFixedWidth(_SLIDER_WIDTH)
        self._percent_button = QToolButton()
        self._percent_button.setObjectName("zoomPercent")
        self._percent_button.setToolTip("Вернуть 100% (Ctrl 0)")

        self._zoom_layout = QHBoxLayout()
        self._zoom_layout.addWidget(self.state_label, 1)
        self._zoom_layout.addWidget(self.selection_label)
        self._zoom_layout.addWidget(self.statistics_label)
        self._zoom_layout.addWidget(self.language_label)
        self._zoom_layout.addWidget(self.error_badge)
        zoom_widgets = (fit_button, smaller_button, self._slider, larger_button, self._percent_button)
        for widget in (self._flow_button, *zoom_widgets):
            self._zoom_layout.addWidget(widget)
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.addWidget(self._view, 1)
        main_layout.addLayout(self._zoom_layout)

        self._slider.valueChanged.connect(self._apply_zoom)
        self._view.zoom_requested.connect(self._zoom_at)
        self._view.viewport_resized.connect(self._on_viewport_resized)
        self._flow_button.clicked.connect(self.toggle_flow)
        _flow.changed.connect(self._on_flow_changed)
        smaller_button.clicked.connect(lambda: self.step_zoom(-1))
        larger_button.clicked.connect(lambda: self.step_zoom(1))
        fit_button.clicked.connect(self.fit_width)
        self._percent_button.clicked.connect(self.reset_zoom)
        self._slider.setValue(ui_state.get(zoom_key, _DEFAULT_ZOOM))
        self._apply_zoom(self._slider.value())
        self._update_flow_button()

    @property
    def zoom(self) -> int:
        """The zoom in percent."""
        return self._slider.value()

    def set_zoom(self, percent: int) -> None:
        """Change the zoom."""
        self._slider.setValue(percent)

    def scroll_bars(self) -> tuple[QScrollBar, QScrollBar]:
        """The horizontal and the vertical scroll bar of the desk, for keeping two desks side by side at the same place."""
        return self._view.horizontalScrollBar(), self._view.verticalScrollBar()

    def focus_desk(self) -> None:
        """Give the keyboard to the desk, so that the arrows and Page Up / Down scroll it."""
        self._view.setFocus()

    def scroll_lines(self, direction: int) -> None:
        """Scroll a few lines down (1) or up (-1)."""
        scroll_bar = self._view.verticalScrollBar()
        scroll_bar.setValue(scroll_bar.value() + direction * _SCROLL_LINES * scroll_bar.singleStep())

    def link_zoom(self, other: "SheetArea") -> None:
        """Keep the zoom of this desk and another one the same, whichever is zoomed."""
        self.zoom_changed.connect(other.set_zoom)
        other.zoom_changed.connect(self.set_zoom)

    def toggle_flow(self) -> None:
        """Switch every desk between pages one under another and pages in rows."""
        _flow.toggle()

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

    def add_status_widget(self, widget: QWidget) -> None:
        """Put a widget in the status bar, after the error badge."""
        self._zoom_layout.insertWidget(self._zoom_layout.indexOf(self.error_badge) + 1, widget)

    def show_language(self, language: str) -> None:
        """Show the proofing language of the text with what it means as the tooltip; nothing for an empty sheet."""
        code, hint = PROOFING.get(language, ("", ""))
        self.language_label.setText(f"Язык: {code}" if code else "")
        self.language_label.setToolTip(hint)

    def show_selection(self, lines: int, filled: int) -> None:
        """Say how many lines are selected (the tooltip: how many of them have text); nothing when none."""
        self.selection_label.setText(f"Выделено строк: {lines}" if lines else "")
        self.selection_label.setToolTip(f"Непустых: {filled}" if lines else "")

    def show_statistics(self, summary: str, details: str) -> None:
        """Show live word and character counts, with the full structure in the tooltip."""
        self.statistics_label.setText(summary)
        self.statistics_label.setToolTip(details)
        self.statistics_label.setVisible(bool(summary))

    def add_sheet(self, sheet: PoemSheet) -> None:
        """Put a sheet after the others."""
        self._sheets[sheet] = self._scene.addWidget(sheet)
        sheet.set_columns(self._columns)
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
        self._view.ensureVisible(QRectF(position.x() + page_pixels()[0] / 2, position.y(), 1, height), 0, 0)
        self._center_horizontally()

    def focus_line(self, sheet: PoemSheet, number: int) -> None:
        """Put the keyboard into a sheet and select a line of it."""
        self._view.setFocus()
        self._scene.setFocusItem(self._sheets[sheet])
        sheet.go_to_line(number)
        self.reveal_cursor(sheet)

    def reveal_cursor(self, sheet: PoemSheet) -> None:
        """Scroll so that the current place of a sheet is visible."""
        scene_rectangle = self._sheets[sheet].mapRectToScene(QRectF(sheet.current_rectangle()))
        self._view.ensureVisible(scene_rectangle, _CURSOR_MARGIN, _CURSOR_MARGIN)

    def fit_width(self) -> None:
        """Zoom so that the sheet fills the width of the view."""
        available = self._view.viewport().width() - 2 * _SHEET_GAP
        self._slider.setValue(int(100 * available / page_pixels()[0]))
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
        self._fit_columns()
        self._percent_button.setText(f"{percent}%")
        ui_state.set(self._zoom_key, percent)
        self.zoom_changed.emit(percent)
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
        if self._fits_width():  # nothing to scroll sideways: Qt centers the sheets
            window.setX(self._content.left())
            window.setWidth(self._content.width() + self._scroll_bar_room())
        self._scene.setSceneRect(self._content.united(window))
        self._view.centerOn(center)

    def _fit_columns(self) -> bool:
        """Give the sheets as many columns of pages as a row holds at this zoom; True when that number changed."""
        page = page_pixels()[0]
        self._room = page
        if _flow.in_rows:
            self._room = max(page, self._view.viewport().width() / self._view.transform().m22() - 2 * _SHEET_GAP)
        columns = int((self._room + PAGE_GAP) // (page + PAGE_GAP))
        changed = columns != self._columns
        self._columns = columns
        for sheet in self._sheets:
            sheet.set_columns(self._columns)
        self._arrange()  # a wider or narrower row moves sheets that kept their size
        return changed

    def _on_viewport_resized(self) -> None:
        if self._fit_columns() or self._fits_width():
            self._center_horizontally()

    def _fits_width(self) -> bool:
        """True while the sheets are not wider than the view."""
        return self._content.width() <= self._view.viewport().width() / self._view.transform().m22()

    def _on_flow_changed(self) -> None:
        self._update_flow_button()
        self._fit_columns()
        self._center_horizontally()

    def _update_flow_button(self) -> None:
        """Show the flow the desks have now."""
        self._flow_button.set_icon_name(*(_ROWS_BUTTON if _flow.in_rows else _COLUMN_BUTTON))

    def _center_horizontally(self) -> None:
        rectangle = QRectF(self._content)
        if self._fits_width():
            rectangle.setWidth(rectangle.width() + self._scroll_bar_room())
        self._scene.setSceneRect(rectangle)
        visible = self._view.mapToScene(self._view.viewport().rect().center())
        self._view.centerOn(self._content.center().x(), visible.y())

    def _scroll_bar_room(self) -> float:
        """The width in scene units that the vertical scroll bar takes: Qt centers a narrow scene without it."""
        return (self._view.maximumViewportSize().width() - self._view.viewport().width()) / self._view.transform().m22()

    def _arrange(self) -> None:
        left = top = row_height = right = 0
        for sheet, proxy in self._sheets.items():
            if left and left + sheet.width() > self._room:  # the row is full: the next sheet starts a new one
                left, top, row_height = 0, top + row_height + _SHEET_GAP, 0
            proxy.setPos(left, top)
            right = max(right, left + sheet.width())
            left += sheet.width() + _SHEET_GAP
            row_height = max(row_height, sheet.height())
        self._content = QRectF(-_SHEET_GAP, -_SHEET_GAP, right + 2 * _SHEET_GAP, top + row_height + 2 * _SHEET_GAP)
        # keep the sideways position chosen by zooming while the sheets grow
        if self._fits_width():
            self._center_horizontally()
            return
        current = self._scene.sceneRect()
        rectangle = QRectF(self._content)
        if not current.isNull():
            rectangle.setLeft(min(current.left(), rectangle.left()))
            rectangle.setRight(max(current.right(), rectangle.right()))
        self._scene.setSceneRect(rectangle)
