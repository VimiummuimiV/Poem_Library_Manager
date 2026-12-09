"""Fonts bundled with the application."""

from PyQt6.QtGui import QFontDatabase

from helpers.data import get_resource_dir


def load_bundled_fonts() -> None:
    """Make the fonts of the fonts folder available to the application."""
    for path in sorted(get_resource_dir("fonts").glob("*.ttf")):
        QFontDatabase.addApplicationFont(str(path))
