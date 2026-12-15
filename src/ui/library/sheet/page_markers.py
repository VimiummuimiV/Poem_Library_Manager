"""Buttons in the margin of a sheet at the pages the writer started with Ctrl+Enter: one click takes the break away."""

from PyQt6.QtCore import QObject, Qt, pyqtSignal
from PyQt6.QtWidgets import QWidget

from components.icon_button import IconButton
from ui.library.sheet.page_layout import PageBreak

_MARKER_SIZE = 24
_ICON_SIZE = 16
_MARGIN_GAP = 4  # between the button and the text
_EDGE = 2
BREAK_ICON = "line/page-break-line.svg"
_TOOLTIP = "Убрать разрыв страницы (Backspace в начале строки)"


class _Marker(IconButton):
    """The button of one page; it tells which page it was clicked on."""

    activated = pyqtSignal(int)

    def __init__(self, page: int, parent: QWidget):
        super().__init__(
            BREAK_ICON, _TOOLTIP, size=_MARKER_SIZE, icon_size=_ICON_SIZE, object_name="pageMarker", parent=parent
        )
        self.page = page
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # the text keeps the keyboard
        self.setCursor(Qt.CursorShape.PointingHandCursor)  # the text around has the beam, which a child would inherit
        self.clicked.connect(lambda: self.activated.emit(self.page))


class PageMarkers(QObject):
    """One button per page the writer started, kept in step with the layout; none while the text cannot change."""

    activated = pyqtSignal(int)

    def __init__(self, area: QWidget):
        super().__init__(area)
        self._area = area
        self._markers: dict[int, _Marker] = {}

    def show_breaks(self, breaks: list[PageBreak], shown: bool) -> None:
        """Make the buttons match the breaks; `shown` False removes them all."""
        wanted = {page_break.page: page_break for page_break in breaks} if shown else {}
        for page in [page for page in self._markers if page not in wanted]:
            self._markers.pop(page).deleteLater()
        for page, page_break in wanted.items():
            marker = self._markers.get(page)
            if marker is None:
                marker = self._markers[page] = _Marker(page, self._area)
                marker.activated.connect(self.activated)
                marker.show()
            marker.move(max(page_break.x - _MARKER_SIZE - _MARGIN_GAP, _EDGE), page_break.y)
