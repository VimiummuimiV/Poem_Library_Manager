"""Theme-aware SVG icons and the icon-only button."""
from functools import lru_cache

from PyQt6.QtCore import QSize, Qt
from PyQt6.QtGui import QColor, QIcon, QPainter, QPixmap
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import QToolButton

from helpers.data import get_resource_dir
from themes.theme import theme_manager

_ICON_PIXEL_SIZE = 48
_DEFAULT_BUTTON_SIZE = 32
_DEFAULT_ICON_SIZE = 20


def _tint(renderer: QSvgRenderer, color: QColor) -> QPixmap:
    pixmap = QPixmap(_ICON_PIXEL_SIZE, _ICON_PIXEL_SIZE)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    renderer.render(painter)
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    painter.fillRect(pixmap.rect(), color)
    painter.end()
    return pixmap


@lru_cache(maxsize=256)
def _tinted_icon(path: str, normal: int, disabled: int) -> QIcon:
    renderer = QSvgRenderer(path)
    icon = QIcon()
    icon.addPixmap(_tint(renderer, QColor.fromRgba(normal)), QIcon.Mode.Normal)
    icon.addPixmap(_tint(renderer, QColor.fromRgba(disabled)), QIcon.Mode.Disabled)
    return icon


def load_icon(name: str, color: QColor | None = None) -> QIcon:
    """Load an SVG from icons/ (e.g. "line/search-line.svg") recolored for the current theme."""
    tokens = theme_manager.tokens
    normal = color or QColor(tokens["icon"])
    return _tinted_icon(str(get_resource_dir("icons") / name), normal.rgba(), QColor(tokens["icon_disabled"]).rgba())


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
        self.setObjectName(object_name)
        self.setToolTip(tooltip)
        self.setCheckable(checkable)
        self.setFixedSize(size, size)
        self.setIconSize(QSize(icon_size, icon_size))
        self.setIcon(load_icon(icon_name))
        theme_manager.theme_changed.connect(self._refresh_icon)

    def set_icon_name(self, icon_name: str) -> None:
        """Change the icon."""
        self._icon_name = icon_name
        self.setIcon(load_icon(icon_name))

    def _refresh_icon(self) -> None:
        self.setIcon(load_icon(self._icon_name))
