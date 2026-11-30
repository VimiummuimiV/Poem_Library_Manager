"""The current theme: applies the qdarktheme base plus the app stylesheet."""
import qdarktheme
from PyQt6.QtCore import QObject, pyqtSignal

from settings.config import config
from themes.palette import PALETTES
from themes.stylesheet import build_stylesheet


class ThemeManager(QObject):
    """Applies the theme to the application; it knows no colors itself."""

    theme_changed = pyqtSignal()

    def __init__(self):
        super().__init__()
        self._name = config.get("theme")

    @property
    def name(self) -> str:
        """The current theme name: dark or light."""
        return self._name

    @property
    def tokens(self) -> dict[str, str]:
        """The color tokens of the current theme."""
        return PALETTES[self._name]

    def apply(self) -> None:
        """Apply the current theme to the running application."""
        qdarktheme.setup_theme(
            self._name,
            custom_colors={"primary": self.tokens["accent"]},
            additional_qss=build_stylesheet(self._name),
        )
        self.theme_changed.emit()

    def toggle(self) -> None:
        """Switch between the dark and the light theme and remember the choice."""
        self._name = "light" if self._name == "dark" else "dark"
        config.set("theme", self._name)
        self.apply()


theme_manager = ThemeManager()
