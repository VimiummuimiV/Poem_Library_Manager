"""A small counter badge with an icon, for the duplicates and the errors of a poem."""

from PyQt6.QtCore import QSize, Qt
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QToolButton

from components.icon_button import load_icon
from themes.theme import theme_manager

_ICON_SIZE = 14


class BadgeButton(QToolButton):
    """Shows a count next to an icon and hides itself at zero; the look is set by the object name in the styles."""

    def __init__(self, icon_name: str, tooltip: str, object_name: str, color_token: str, parent=None):
        super().__init__(parent)
        self.setObjectName(object_name)
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.setIconSize(QSize(_ICON_SIZE, _ICON_SIZE))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._icon_name = icon_name
        self._tooltip = tooltip
        self._color_token = color_token
        self.hide()
        self._update_icon()
        theme_manager.theme_changed.connect(self._update_icon)

    def set_count(self, count: int) -> None:
        """Show the count, or hide the badge for zero."""
        self.setVisible(bool(count))
        self.setText(str(count))
        self.setToolTip(self._tooltip.format(count=count))

    def _update_icon(self) -> None:
        self.setIcon(load_icon(self._icon_name, QColor(theme_manager.tokens[self._color_token])))
