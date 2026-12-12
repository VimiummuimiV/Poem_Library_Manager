"""Fonts bundled with the application."""

from functools import lru_cache

from PyQt6.QtGui import QFont, QFontDatabase, QFontMetricsF

from helpers.data import get_resource_dir


def load_bundled_fonts() -> None:
    """Make the fonts of the fonts folder available to the application."""
    for path in sorted(get_resource_dir("fonts").glob("*.ttf")):
        QFontDatabase.addApplicationFont(str(path))


UNITS_PER_POINT = 20  # text of printed pages is laid out at 20 pixels to the point: no rounding to screen pixels


@lru_cache(maxsize=256)
def font_height(family: str, points: float, bold: bool, italic: bool) -> float:
    """Height of a line of the font in points, as the lines of printed pages measure it."""
    font = QFont()
    font.setFamilies([family])
    font.setPixelSize(max(1, round(points * UNITS_PER_POINT)))
    font.setBold(bold)
    font.setItalic(italic)
    metrics = QFontMetricsF(font)
    return (metrics.ascent() + metrics.descent() + max(metrics.leading(), 0)) / UNITS_PER_POINT
