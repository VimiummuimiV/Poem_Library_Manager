"""Theme-aware SVG icons (drawn as vectors, sharp at any size) and the icon-only button."""

from functools import lru_cache

from PyQt6.QtCore import QByteArray, QRect, QRectF, QSize, Qt
from PyQt6.QtGui import QColor, QIcon, QIconEngine, QPainter, QPixmap, QPixmapCache
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import QMenu, QStyle, QStyleOptionToolButton, QStylePainter, QToolButton

from helpers.data import get_resource_dir
from themes.theme import theme_manager

_DEFAULT_BUTTON_SIZE = 32
_DEFAULT_ICON_SIZE = 20


@lru_cache(maxsize=512)
def _renderer(name: str, color: int) -> QSvgRenderer:
    """Return the renderer of an icon drawn in one color."""
    source = (get_resource_dir("icons") / name).read_bytes()
    return QSvgRenderer(QByteArray(source.replace(b"currentColor", QColor.fromRgba(color).name().encode())))


class _SvgIconEngine(QIconEngine):
    """Renders the SVG for exactly the size and screen scale asked for; pixmaps are kept, a menu asks for them on every paint."""

    def __init__(self, name: str, color: int, disabled_color: int):
        super().__init__()
        self._name = name
        self._color = color
        self._disabled_color = disabled_color

    def paint(self, painter, rect, mode, state):
        """Draw the icon into rect."""
        _renderer(self._name, self._color_for(mode)).render(painter, QRectF(rect))

    def pixmap(self, size, mode, state):
        """Return a transparent pixmap of the icon."""
        key = f"{self._name}|{self._color_for(mode)}|{size.width()}x{size.height()}"
        if (pixmap := QPixmapCache.find(key)) is None:
            pixmap = QPixmap(size)
            pixmap.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pixmap)
            self.paint(painter, QRect(0, 0, size.width(), size.height()), mode, state)
            painter.end()
            QPixmapCache.insert(key, pixmap)
        return pixmap

    def clone(self):
        """Return a copy."""
        return _SvgIconEngine(self._name, self._color, self._disabled_color)

    def _color_for(self, mode) -> int:
        return self._disabled_color if mode == QIcon.Mode.Disabled else self._color


@lru_cache(maxsize=512)
def _icon(name: str, color: int, disabled_color: int) -> QIcon:
    """Return the icon of a file in two colors, made once: trees and menus ask for the same icons again and again."""
    return QIcon(_SvgIconEngine(name, color, disabled_color))


def load_icon(name: str, color: QColor | None = None) -> QIcon:
    """Load an SVG from icons/ (e.g. "fill/search-fill.svg") recolored for the current theme."""
    tokens = theme_manager.tokens
    normal = color or QColor(tokens["icon"])
    return _icon(name, normal.rgba(), QColor(tokens["icon_disabled"]).rgba())


class IconButton(QToolButton):
    """A flat icon-only button; its tooltip says what it does and its icon follows the theme."""

    def __init__(
        self,
        icon_name: str,
        tooltip: str,
        *,
        checkable: bool = False,
        size: int = _DEFAULT_BUTTON_SIZE,
        icon_size: int = _DEFAULT_ICON_SIZE,
        object_name: str = "iconButton",
        parent=None,
    ):
        super().__init__(parent)
        self._icon_name = icon_name
        self._alert = False
        self.setObjectName(object_name)
        self.setToolTip(tooltip)
        self.setCheckable(checkable)
        self.setFixedSize(size, size)
        self.setIconSize(QSize(icon_size, icon_size))
        self.setIcon(load_icon(icon_name))
        theme_manager.theme_changed.connect(self._refresh_icon)

    def set_icon_name(self, icon_name: str, tooltip: str) -> None:
        """Swap the icon and tooltip of a button with two states."""
        if icon_name == self._icon_name:
            return
        self._icon_name = icon_name
        self.setToolTip(tooltip)
        self.setIcon(load_icon(icon_name))

    def set_alert(self, alert: bool) -> None:
        """Highlight the button with an accent icon and a small status dot."""
        self._alert = alert
        self.update()

    def set_instant_menu(self, menu: QMenu) -> None:
        """Open the menu on a click of the button."""
        self.setMenu(menu)
        self.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)

    def _refresh_icon(self) -> None:
        self.setIcon(load_icon(self._icon_name))

    def paintEvent(self, event):
        """Draw the icon straight onto the button, so it stays sharp on a zoomed sheet."""
        painter = QStylePainter(self)
        option = QStyleOptionToolButton()
        self.initStyleOption(option)
        option.icon = QIcon()
        painter.drawComplexControl(QStyle.ComplexControl.CC_ToolButton, option)
        tokens = theme_manager.tokens
        color = QColor(
            tokens["accent"]
            if self._alert and self.isEnabled()
            else tokens["icon" if self.isEnabled() else "icon_disabled"]
        )
        area = QRectF(0, 0, self.iconSize().width(), self.iconSize().height())
        area.moveCenter(QRectF(self.rect()).center())
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        _renderer(self._icon_name, color.rgba()).render(painter, area)
        if self._alert:
            self._paint_alert_dot(painter, tokens["accent"])

    def _paint_alert_dot(self, painter: QPainter, color: str) -> None:
        """Draw an 8px accent dot near the upper-right corner of the button."""
        dot = QRectF(self.width() - 12, 4, 8, 8)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(color))
        painter.drawEllipse(dot)
