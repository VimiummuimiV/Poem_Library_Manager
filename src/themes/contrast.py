"""Readability of text colors: the WCAG contrast ratio."""

from PyQt6.QtGui import QColor

_CHANNEL_WEIGHTS = (0.2126, 0.7152, 0.0722)
_LIGHTNESS_STEPS = 20


def _luminance(color: QColor) -> float:
    channels = (color.redF(), color.greenF(), color.blueF())
    linear = (value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4 for value in channels)
    return sum(weight * value for weight, value in zip(_CHANNEL_WEIGHTS, linear))


def contrast_ratio(first: QColor, second: QColor) -> float:
    """Return the contrast of two colors, from 1 (equal) to 21 (black on white)."""
    darker, lighter = sorted((_luminance(first), _luminance(second)))
    return (lighter + 0.05) / (darker + 0.05)


def readable_color(color: QColor, behind: QColor, minimum: float) -> QColor:
    """Return the color made lighter or darker, keeping its hue, until it can be read on behind."""
    black, white = QColor("black"), QColor("white")
    target = 1.0 if contrast_ratio(white, behind) >= contrast_ratio(black, behind) else 0.0
    hue, saturation, lightness, _ = color.getHslF()
    for step in range(1, _LIGHTNESS_STEPS + 1):
        adjusted = QColor.fromHslF(hue, saturation, lightness + (target - lightness) * step / _LIGHTNESS_STEPS)
        if contrast_ratio(adjusted, behind) >= minimum:
            return adjusted
    return white if target else black
