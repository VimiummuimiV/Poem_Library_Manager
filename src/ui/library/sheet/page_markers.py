"""Buttons in the margin of a sheet at the pages that start by a break or by a stanza kept whole: one click undoes it."""

from PyQt6.QtCore import QObject, Qt, pyqtSignal
from PyQt6.QtWidgets import QWidget

from components.icon_button import IconButton
from ui.library.sheet.page_layout import BREAK, MOVED, SPLIT, Transfer

_MARKER_SIZE = 24
_ICON_SIZE = 16
_MARGIN_GAP = 4  # between the button and the text
_EDGE = 2
# kind -> icon and tooltip of the button
_LOOKS = {
    BREAK: ("line/page-break-line.svg", "Убрать разрыв страницы (Backspace в начале строки)"),
    MOVED: (
        "fill/arrow-up-fill.svg",
        "Строфа перенесена на эту страницу целиком. Разрешить разрыв строфы между страницами",
    ),
    SPLIT: ("fill/arrow-down-fill.svg", "Строфа разорвана между страницами. Перенести её на эту страницу целиком"),
}


class _Marker(IconButton):
    """The button of one page; it tells which page it was clicked on."""

    activated = pyqtSignal(int)

    def __init__(self, transfer: Transfer, parent: QWidget):
        icon_name, tooltip = _LOOKS[transfer.kind]
        super().__init__(
            icon_name, tooltip, size=_MARKER_SIZE, icon_size=_ICON_SIZE, object_name="pageMarker", parent=parent
        )
        self.page = transfer.page
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # the text keeps the keyboard
        self.setCursor(Qt.CursorShape.PointingHandCursor)  # the text around has the beam, which a child would inherit
        self.clicked.connect(lambda: self.activated.emit(self.page))

    def follow(self, transfer: Transfer) -> None:
        """Take the look and the place of a page's transfer."""
        icon_name, tooltip = _LOOKS[transfer.kind]
        self.set_icon_name(icon_name, tooltip)
        self.move(max(transfer.x - _MARKER_SIZE - _MARGIN_GAP, _EDGE), transfer.y)


class PageMarkers(QObject):
    """One button per transferred page, kept in step with the layout; none are made while the text cannot change."""

    activated = pyqtSignal(int)

    def __init__(self, area: QWidget):
        super().__init__(area)
        self._area = area
        self._markers: dict[int, _Marker] = {}

    def show_transfers(self, transfers: list[Transfer], shown: bool) -> None:
        """Make the buttons match the transfers; `shown` False removes them all."""
        wanted = {transfer.page: transfer for transfer in transfers} if shown else {}
        for page in [page for page in self._markers if page not in wanted]:
            self._markers.pop(page).deleteLater()
        for page, transfer in wanted.items():
            marker = self._markers.get(page)
            if marker is None:
                marker = self._markers[page] = _Marker(transfer, self._area)
                marker.activated.connect(self.activated)
                marker.show()
            marker.follow(transfer)
