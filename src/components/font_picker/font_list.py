"""The list of the font picker: families with a star and a group arrow, styles under them, a sample in every font."""

from dataclasses import dataclass

from PyQt6.QtCore import QAbstractListModel, QEvent, QModelIndex, QPoint, QRect, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QFontDatabase, QIcon, QKeyEvent, QMouseEvent, QPainter, QPalette
from PyQt6.QtWidgets import QAbstractItemView, QListView, QStyle, QStyledItemDelegate, QStyleOptionViewItem, QToolTip

from components.auto_scroll import AutoScroller
from components.icon_button import load_icon
from helpers.font_catalog import FontEntry, FontStyle
from themes.theme import theme_manager

ROW_ROLE = Qt.ItemDataRole.UserRole
FAVORITE_ROLE = Qt.ItemDataRole.UserRole + 1

_ROW_HEIGHT = 28
_ICON_SIZE = 16
_STAR_LEFT = 10
_ARROW_LEFT = 36
_NAME_LEFT = 62
_STYLE_NAME_LEFT = 78
_RIGHT_MARGIN = 12
_TAG_WIDTH = 34
_SAMPLE_WIDTH = 150
_GAP = 8
_ROW_RADIUS = 6
_ROW_INSET = 2
_SAMPLE_PIXELS = 17
_TAG_POINT_SIZE = 8
_STAR = "fill/star-outline-fill.svg"
_STAR_FILLED = "fill/star-filled-fill.svg"
_ARROW_COLLAPSED = "fill/arrow-right-s-fill.svg"
_ARROW_EXPANDED = "fill/arrow-down-s-fill.svg"


@dataclass(frozen=True)
class FontRow:
    """A family row, or one of its style rows when style is set."""

    entry: FontEntry
    style: FontStyle | None = None


def sample_text(entry: FontEntry) -> str:
    """Return a sample in a script the family can draw."""
    return "Образец текста" if entry.supports_cyrillic else "Sample text"


def row_font(row: FontRow, pixel_size: int) -> QFont:
    """Return the font of a row: the family, or the exact style of a style row."""
    font = QFont(row.entry.family) if row.style is None else QFontDatabase.font(row.entry.family, row.style.name, 10)
    font.setPixelSize(pixel_size)
    return font


def _icon_rect(row: QRect, left: int) -> QRect:
    return QRect(row.left() + left, row.top() + (row.height() - _ICON_SIZE) // 2, _ICON_SIZE, _ICON_SIZE)


def star_rect(row: QRect) -> QRect:
    """Return where the star of a row is."""
    return _icon_rect(row, _STAR_LEFT)


def arrow_rect(row: QRect) -> QRect:
    """Return where the group arrow of a row is."""
    return _icon_rect(row, _ARROW_LEFT)


class FontListModel(QAbstractListModel):
    """The rows of the shown families; a family with several styles can be opened to show them."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._entries: list[FontEntry] = []
        self._rows: list[FontRow] = []
        self._expanded: set[str] = set()
        self._favorites: set[str] = set()

    def rowCount(self, parent=QModelIndex()):
        """Return the number of rows."""
        return 0 if parent.isValid() else len(self._rows)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        """Return the row, its family name or whether the family is a favorite."""
        if not index.isValid():
            return None
        row = self._rows[index.row()]
        if role == ROW_ROLE:
            return row
        if role == FAVORITE_ROLE:
            return row.entry.family in self._favorites
        if role == Qt.ItemDataRole.DisplayRole:
            return row.entry.family if row.style is None else row.style.name
        return None

    def set_entries(self, entries: list[FontEntry]) -> None:
        """Show these families, in this order."""
        self._entries = entries
        self._rebuild()

    def set_favorites(self, favorites: set[str]) -> None:
        """Set which families get a filled star."""
        self._favorites = favorites
        if self._rows:
            self.dataChanged.emit(self.index(0), self.index(len(self._rows) - 1), [FAVORITE_ROLE])

    def is_expanded(self, family: str) -> bool:
        """Say whether the styles of a family are shown."""
        return family in self._expanded

    def toggle_group(self, family: str, everything: bool) -> None:
        """Open or close the styles of a family, or of every family with styles when everything is set."""
        opening = family not in self._expanded
        if everything:
            self._expanded = {entry.family for entry in self._entries if len(entry.styles) > 1} if opening else set()
            self._rebuild()
            return
        number = self.row_of_family(family)
        count = len(self._rows[number].entry.styles)
        if opening:
            self._expanded.add(family)
            self.beginInsertRows(QModelIndex(), number + 1, number + count)
            self._rows[number + 1 : number + 1] = [
                FontRow(self._rows[number].entry, style) for style in self._rows[number].entry.styles
            ]
            self.endInsertRows()
        else:
            self._expanded.discard(family)
            self.beginRemoveRows(QModelIndex(), number + 1, number + count)
            del self._rows[number + 1 : number + 1 + count]
            self.endRemoveRows()

    def row_of_family(self, family: str) -> int:
        """Return the row of a family, -1 when it is not shown."""
        return next(
            (number for number, row in enumerate(self._rows) if row.style is None and row.entry.family == family), -1
        )

    def _rebuild(self) -> None:
        self.beginResetModel()
        self._rows = []
        for entry in self._entries:
            self._rows.append(FontRow(entry))
            if entry.family in self._expanded and len(entry.styles) > 1:
                self._rows.extend(FontRow(entry, style) for style in entry.styles)
        self.endResetModel()


class FontListDelegate(QStyledItemDelegate):
    """Draws a row: star, arrow, name, kind of file and a sample set in the font itself."""

    def __init__(self, model: FontListModel, parent=None):
        super().__init__(parent)
        self._model = model
        self._current_family = ""
        self._fonts: dict[str, QFont] = {}
        self._icons: dict[str, QIcon] = {}
        self._load_icons()
        theme_manager.theme_changed.connect(self._load_icons)

    def set_current_family(self, family: str) -> None:
        """Mark the family of the text the picker was opened for."""
        self._current_family = family

    def sizeHint(self, option, index):
        """Every row has the same height."""
        return QSize(option.rect.width(), _ROW_HEIGHT)

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        """Draw the row."""
        row: FontRow = index.data(ROW_ROLE)
        tokens = theme_manager.tokens
        rect = option.rect
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        background = (
            QColor(tokens["accent_soft"])
            if option.state & QStyle.StateFlag.State_Selected
            else (QColor(tokens["hover_bg"]) if option.state & QStyle.StateFlag.State_MouseOver else None)
        )
        if background is not None:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(background)
            painter.drawRoundedRect(rect.adjusted(_ROW_INSET, 1, -_ROW_INSET, -1), _ROW_RADIUS, _ROW_RADIUS)
        text_color = option.palette.color(QPalette.ColorRole.Text)
        if row.style is None:
            self._paint_family(
                painter, option, row, index.data(FAVORITE_ROLE), text_color, QColor(tokens["text_muted"])
            )
        else:
            self._paint_text(
                painter,
                rect,
                _STYLE_NAME_LEFT,
                rect.width() - _STYLE_NAME_LEFT - _RIGHT_MARGIN,
                row.style.name,
                text_color,
            )
        painter.restore()

    def _paint_family(
        self, painter, option, row: FontRow, is_favorite: bool, text_color: QColor, muted: QColor
    ) -> None:
        rect = option.rect
        entry = row.entry
        star_icon = self._icons["star_filled" if is_favorite else "star"]
        star_icon.paint(painter, star_rect(rect))
        if len(entry.styles) > 1:
            self._icons["arrow_expanded" if self._model.is_expanded(entry.family) else "arrow"].paint(
                painter, arrow_rect(rect)
            )
        sample_left = rect.right() - _RIGHT_MARGIN - _SAMPLE_WIDTH
        tag_left = sample_left - _GAP - _TAG_WIDTH
        is_current = entry.family == self._current_family
        self._paint_text(
            painter,
            rect,
            _NAME_LEFT,
            tag_left - _GAP - _NAME_LEFT - rect.left(),
            entry.family,
            QColor(theme_manager.tokens["accent"]) if is_current else text_color,
        )
        tag_font = QFont(option.font)
        tag_font.setPointSize(_TAG_POINT_SIZE)
        painter.setFont(tag_font)
        painter.setPen(muted)
        painter.drawText(
            QRect(tag_left, rect.top(), _TAG_WIDTH, rect.height()), Qt.AlignmentFlag.AlignCenter, entry.kind
        )
        sample_rect = QRect(sample_left, rect.top(), _SAMPLE_WIDTH, rect.height())
        painter.setClipRect(sample_rect)
        painter.setFont(self._family_font(entry.family))
        painter.setPen(text_color)
        painter.drawText(sample_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, sample_text(entry))

    def _paint_text(self, painter: QPainter, rect: QRect, left: int, width: int, text: str, color: QColor) -> None:
        painter.setPen(color)
        text_rect = QRect(rect.left() + left, rect.top(), max(width, 0), rect.height())
        painter.drawText(
            text_rect,
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            painter.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, text_rect.width()),
        )

    def _family_font(self, family: str) -> QFont:
        if family not in self._fonts:
            font = QFont(family)
            font.setPixelSize(_SAMPLE_PIXELS)
            self._fonts[family] = font
        return self._fonts[family]

    def _load_icons(self) -> None:
        tokens = theme_manager.tokens
        muted = QColor(tokens["text_muted"])
        self._icons = {
            "star": load_icon(_STAR, muted),
            "star_filled": load_icon(_STAR_FILLED, QColor(tokens["accent"])),
            "arrow": load_icon(_ARROW_COLLAPSED),
            "arrow_expanded": load_icon(_ARROW_EXPANDED),
        }


class FontListView(QListView):
    """Clicks on the star, on the arrow and on a row become signals; the middle button scrolls like on the other lists."""

    favorite_clicked = pyqtSignal(str)
    group_clicked = pyqtSignal(str, bool)
    row_chosen = pyqtSignal(object)
    row_hovered = pyqtSignal(object)  # a FontRow, None when the pointer left the rows

    def __init__(self, model: FontListModel, parent=None):
        super().__init__(parent)
        self._model = model
        self._hovered_row: FontRow | None = None
        self.setObjectName("fontList")
        self.setModel(model)
        self.delegate = FontListDelegate(model, self)
        self.setItemDelegate(self.delegate)
        self.setMouseTracking(True)
        self.setUniformItemSizes(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.verticalScrollBar().setSingleStep(_ROW_HEIGHT)
        self.setFrameShape(QListView.Shape.NoFrame)
        AutoScroller(self)

    def current_row(self) -> FontRow | None:
        """Return the row under the keyboard cursor."""
        return self.currentIndex().data(ROW_ROLE)

    def select_family(self, family: str) -> None:
        """Select the row of a family and bring it to the middle."""
        number = self._model.row_of_family(family)
        if number < 0:
            self.setCurrentIndex(QModelIndex())
            return
        index = self._model.index(number)
        self.setCurrentIndex(index)
        self.scrollTo(index, QAbstractItemView.ScrollHint.PositionAtCenter)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        """A click on the star or the arrow acts on its family, a click anywhere else chooses the row."""
        index = self.indexAt(event.position().toPoint())
        if event.button() != Qt.MouseButton.LeftButton or not index.isValid():
            super().mouseReleaseEvent(event)
            return
        row: FontRow = index.data(ROW_ROLE)
        rect = self.visualRect(index)
        point = event.position().toPoint()
        if row.style is None and star_rect(rect).contains(point):
            self.favorite_clicked.emit(row.entry.family)
        elif row.style is None and len(row.entry.styles) > 1 and arrow_rect(rect).contains(point):
            self.group_clicked.emit(row.entry.family, bool(event.modifiers() & Qt.KeyboardModifier.AltModifier))
        else:
            self.row_chosen.emit(row)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        """Tell which row the pointer is on."""
        super().mouseMoveEvent(event)
        self._hover(self.indexAt(event.position().toPoint()).data(ROW_ROLE))

    def leaveEvent(self, event) -> None:
        """The pointer left the list."""
        super().leaveEvent(event)
        self._hover(None)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        """Enter chooses the row, Right and Left open and close the styles of its family."""
        row = self.current_row()
        key = event.key()
        if row is not None and key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.row_chosen.emit(row)
        elif row is not None and key in (Qt.Key.Key_Right, Qt.Key.Key_Left) and len(row.entry.styles) > 1:
            if self._model.is_expanded(row.entry.family) == (key == Qt.Key.Key_Left):
                self.group_clicked.emit(row.entry.family, False)
                self.select_family(row.entry.family)
        else:
            super().keyPressEvent(event)

    def currentChanged(self, current, previous) -> None:
        """The keyboard cursor moved to a row: show it like a hovered one."""
        super().currentChanged(current, previous)
        self._hover(current.data(ROW_ROLE))

    def viewportEvent(self, event) -> bool:
        """Explain the star and the arrow in a tooltip."""
        if event.type() != QEvent.Type.ToolTip:
            return super().viewportEvent(event)
        QToolTip.showText(event.globalPos(), self._control_tooltip(event.pos()), self)
        return True

    def _control_tooltip(self, point: QPoint) -> str:
        index = self.indexAt(point)
        row: FontRow | None = index.data(ROW_ROLE)
        if row is None or row.style is not None:
            return ""
        rect = self.visualRect(index)
        if star_rect(rect).contains(point):
            return "Убрать из избранного" if index.data(FAVORITE_ROLE) else "В избранное"
        if len(row.entry.styles) > 1 and arrow_rect(rect).contains(point):
            action = "Свернуть" if self._model.is_expanded(row.entry.family) else "Развернуть"
            return f"{action} (Alt + щелчок: все группы)"
        return ""

    def _hover(self, row: FontRow | None) -> None:
        if row != self._hovered_row:
            self._hovered_row = row
            self.row_hovered.emit(row)
