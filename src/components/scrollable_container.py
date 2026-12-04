"""A reusable scroll area with hidden scrollbars, wheel scrolling and middle-button panning."""
from PyQt6.QtCore import QEvent, QSize, Qt
from PyQt6.QtWidgets import QApplication, QFrame, QScrollArea, QSizePolicy, QVBoxLayout, QWidget


class ScrollableContainer(QWidget):
    """Wrap any widget in a scroll area that can be navigated without visible scrollbars."""

    def __init__(self, content: QWidget | None = None, orientation=Qt.Orientation.Horizontal, parent=None):
        super().__init__(parent)
        self.setObjectName("scrollableContainer")
        self._orientation = orientation
        if orientation == Qt.Orientation.Horizontal:
            self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        else:
            self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
        self._scroll_area = QScrollArea()
        self._scroll_area.setObjectName("scrollableArea")
        self._scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll_area.setWidgetResizable(False)
        self._scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll_area.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self._scroll_area.setMinimumSize(0, 0)
        self._scroll_area.viewport().setObjectName("scrollableViewport")
        self._dragging = False
        self._drag_start_position = None
        self._drag_start_value = None
        self._filtered_widgets = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._scroll_area)
        self._scroll_area.viewport().installEventFilter(self)
        if content is not None:
            self.set_widget(content)

    def set_widget(self, content: QWidget) -> None:
        """Set the widget whose contents should be scrollable."""
        for widget in self._filtered_widgets:
            widget.removeEventFilter(self)
        self._filtered_widgets.clear()
        self._scroll_area.takeWidget()
        self._scroll_area.setWidget(content)
        self._filtered_widgets = [content, *content.findChildren(QWidget)]
        for widget in self._filtered_widgets:
            widget.installEventFilter(self)
        self._sync_content_size()
        self.updateGeometry()

    def sizeHint(self) -> QSize:
        """Prefer the content size so the container does not grow beyond it on the fixed axis."""
        content = self._scroll_area.widget()
        if content is None:
            return super().sizeHint()
        return content.sizeHint().expandedTo(content.minimumSizeHint())

    def minimumSizeHint(self) -> QSize:
        """Minimum follows the content."""
        content = self._scroll_area.widget()
        if content is None:
            return super().minimumSizeHint()
        return content.minimumSizeHint()

    def _scrollbar(self):
        if self._orientation == Qt.Orientation.Vertical:
            return self._scroll_area.verticalScrollBar()
        return self._scroll_area.horizontalScrollBar()

    def _sync_content_size(self) -> None:
        content = self._scroll_area.widget()
        if content is None:
            return
        content.adjustSize()
        hint = content.sizeHint().expandedTo(content.minimumSizeHint())
        if self._orientation == Qt.Orientation.Horizontal:
            # Keep preferred height; only stretch width if the viewport is wider is not wanted
            # (content stays at preferred size so scroll works and height stays content-sized).
            content.resize(hint.width(), hint.height())
        else:
            content.resize(hint.width(), hint.height())

    def resizeEvent(self, event) -> None:
        """Keep the content size in sync after the viewport changes."""
        super().resizeEvent(event)
        self._sync_content_size()

    def eventFilter(self, watched, event):
        """Scroll with the wheel or drag the content with the middle mouse button."""
        if watched not in self._filtered_widgets and watched is not self._scroll_area.viewport():
            return super().eventFilter(watched, event)

        kind = event.type()
        if kind == QEvent.Type.Wheel:
            delta = event.angleDelta().x()
            if self._orientation == Qt.Orientation.Vertical or not delta:
                delta = event.angleDelta().y()
            if delta:
                self._scrollbar().setValue(self._scrollbar().value() - delta // 2)
                return True

        if kind == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.MiddleButton:
            self._dragging = True
            self._drag_start_position = event.globalPosition().toPoint()
            self._drag_start_value = self._scrollbar().value()
            QApplication.setOverrideCursor(Qt.CursorShape.ClosedHandCursor)
            return True

        if kind == QEvent.Type.MouseMove and self._dragging:
            position = event.globalPosition().toPoint()
            delta = position - self._drag_start_position
            offset = delta.y() if self._orientation == Qt.Orientation.Vertical else delta.x()
            self._scrollbar().setValue(self._drag_start_value - offset)
            return True

        if kind == QEvent.Type.MouseButtonRelease and self._dragging and event.button() == Qt.MouseButton.MiddleButton:
            self._dragging = False
            self._drag_start_position = None
            self._drag_start_value = None
            QApplication.restoreOverrideCursor()
            return True

        return super().eventFilter(watched, event)
