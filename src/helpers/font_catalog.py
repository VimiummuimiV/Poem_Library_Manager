"""The installed font families with their class, kind and shape numbers, for the font picker."""

import math
import re
import time
from collections import deque
from dataclasses import dataclass
from functools import lru_cache

import numpy
from PyQt6.QtCore import QObject, QPointF, QTimer
from PyQt6.QtGui import QFont, QFontDatabase, QFontMetricsF, QImage, QPainter, QRawFont

SERIF = "serif"
SLAB_SERIF = "slab_serif"
SANS_SERIF = "sans_serif"
SCRIPT = "script"
MONOSPACE = "monospace"
HANDWRITTEN = "handwritten"
BLACKLETTER = "blackletter"
DECORATIVE = "decorative"

VARIABLE = "VAR"
OPENTYPE = "OT"
TRUETYPE = "TT"

_BLACKLETTER_NAMES = ("fraktur", "blackletter", "old english", "textura")
_DECORATIVE_WORDS = frozenset(
    {
        "decorative",
        "ornament",
        "ornaments",
        "stencil",
        "inline",
        "shadow",
        "outline",
        "poster",
        "dingbats",
        "emoji",
        "wingdings",
        "webdings",
    }
)
_SCRIPT_WORDS = frozenset(
    {
        "script",
        "brush",
        "calligraphy",
        "calligraphic",
        "chancery",
        "cursive",
        "copperplate",
        "vivaldi"
    }
)
_HANDWRITTEN_WORDS = frozenset(
    {
        "hand",
        "handwriting",
        "handwritten",
        "marker",
        "comic",
        "chalk",
        "chalkboard",
        "sketch",
        "pencil"
    }
)

_SAMPLE_GLYPH = "H"
_SHAPE_LETTERS = "onmiH"
_PROBE_PIXELS = 90
_CANVAS_PIXELS = 128
_GLYPH_ORIGIN = QPointF(20, 105)
_INK_LIMIT = 128
_MINIMUM_GLYPH_ROWS = 8
_STEM_ROW = 0.25  # where the left stem is measured: above the crossbar
_SERIF_ROWS = 0.06  # the top rows searched for the widest serif
_SERIF_WIDTH_RATIO = 1.45  # a stem this much wider at the top than in the middle has serifs
_SERIF_BASE_RATIO = 1.3  # a row of the foot this much wider than the stem belongs to the serif
_SLAB_THICKNESS = 0.6  # serif thickness over stem width: slab serifs are as thick as the stem
_STEM_WEIGHT = 4.0  # stem width counts more than a letter width in the distance of two shapes
_MARKED_STYLE_WEIGHT = QFont.Weight.DemiBold.value
_EQUAL_ADVANCE = 0.001  # i as wide as m: a monospaced font
_CFF_PROFILE_BYTES = 6  # the size of the `maxp` table of a font with CFF outlines, 32 for TrueType ones
_SLICE_SECONDS = 0.004
_SLICE_INTERVAL_MS = 12


@dataclass(frozen=True)
class FontStyle:
    """One style of a family (Regular, Bold Italic, ...) with what it means for bold and italic."""

    name: str
    bold: bool
    italic: bool


@dataclass(frozen=True)
class FontEntry:
    """A family: how it is classed, what kind of file it is, its styles and numbers to compare its shape."""

    family: str
    font_class: str
    kind: str
    styles: tuple[FontStyle, ...]
    supports_cyrillic: bool
    shape: tuple[float, ...]


def _glyph_numbers(font: QFont) -> tuple[float, float, float]:
    """Return stem width over height, serif width over stem width and serif thickness over stem width of the sample glyph."""
    image = QImage(_CANVAS_PIXELS, _CANVAS_PIXELS, QImage.Format.Format_Grayscale8)
    image.fill(255)
    painter = QPainter(image)
    painter.setFont(font)
    painter.drawText(_GLYPH_ORIGIN, _SAMPLE_GLYPH)
    painter.end()
    line = image.bytesPerLine()
    data = numpy.frombuffer(image.constBits().asstring(line * _CANVAS_PIXELS), dtype=numpy.uint8)
    ink = data.reshape(_CANVAS_PIXELS, line)[:, :_CANVAS_PIXELS] < _INK_LIMIT
    rows = numpy.flatnonzero(ink.any(axis=1))
    if rows.size < _MINIMUM_GLYPH_ROWS:
        return 0.0, 1.0, 0.0
    top, bottom = int(rows[0]), int(rows[-1])
    height = bottom - top + 1
    stem = _first_run(ink[top + int(height * _STEM_ROW)])
    if stem == 0:
        return 0.0, 1.0, 0.0
    serif_width = max(_first_run(ink[row]) for row in range(top, top + max(2, int(height * _SERIF_ROWS))))
    thickness = 0
    for row in range(bottom, top, -1):
        if _first_run(ink[row]) <= stem * _SERIF_BASE_RATIO:
            break
        thickness += 1
    return stem / height, serif_width / stem, thickness / stem


def _first_run(row: numpy.ndarray) -> int:
    """Return the length of the first run of ink in a row of pixels, 0 for an empty row."""
    columns = numpy.flatnonzero(row)
    if columns.size == 0:
        return 0
    breaks = numpy.flatnonzero(numpy.diff(columns) > 1)
    last = int(breaks[0]) if breaks.size else columns.size - 1
    return int(columns[last] - columns[0] + 1)


def _font_class(family: str, is_monospace: bool, is_symbol: bool, serif_ratio: float, serif_thickness: float) -> str:
    """Name decides the lettering classes, the shape of the sample glyph decides serif, slab serif and sans serif."""
    name = family.casefold()
    words = set(re.findall(r"[a-z]+", name))
    if any(part in name for part in _BLACKLETTER_NAMES):
        return BLACKLETTER
    if is_symbol or words & _DECORATIVE_WORDS:
        return DECORATIVE
    if words & _SCRIPT_WORDS:
        return SCRIPT
    if words & _HANDWRITTEN_WORDS:
        return HANDWRITTEN
    if is_monospace:
        return MONOSPACE
    if serif_ratio < _SERIF_WIDTH_RATIO:
        return SANS_SERIF
    return SLAB_SERIF if serif_thickness >= _SLAB_THICKNESS else SERIF


def _font_kind(font: QFont) -> str:
    """Read the tables of the font file: fvar makes it variable, CFF outlines an OpenType, else TrueType."""
    raw = QRawFont.fromFont(font)
    if not raw.isValid():
        return TRUETYPE
    if not raw.fontTable("fvar").isEmpty():
        return VARIABLE
    if raw.fontTable("maxp").size() == _CFF_PROFILE_BYTES:  # the CFF table itself is megabytes to copy
        return OPENTYPE
    return TRUETYPE


def _entry(family: str) -> FontEntry:
    font = QFont(family)
    font.setPixelSize(_PROBE_PIXELS)
    stem, serif_ratio, serif_thickness = _glyph_numbers(font)
    writing_systems = QFontDatabase.writingSystems(family)
    metrics = QFontMetricsF(font)
    letters = [metrics.horizontalAdvance(letter) / _PROBE_PIXELS for letter in _SHAPE_LETTERS]
    is_monospace = (
        QFontDatabase.isFixedPitch(family)
        or abs(letters[_SHAPE_LETTERS.index("i")] - letters[_SHAPE_LETTERS.index("m")]) < _EQUAL_ADVANCE
    )
    font_class = _font_class(
        family, is_monospace, writing_systems == [QFontDatabase.WritingSystem.Symbol], serif_ratio, serif_thickness
    )
    shape = (
        *letters,
        metrics.xHeight() / _PROBE_PIXELS,
        metrics.capHeight() / _PROBE_PIXELS,
        stem * _STEM_WEIGHT,
        serif_ratio,
    )
    styles = tuple(
        FontStyle(name, QFontDatabase.weight(family, name) >= _MARKED_STYLE_WEIGHT, QFontDatabase.italic(family, name))
        for name in QFontDatabase.styles(family)
    )
    return FontEntry(
        family, font_class, _font_kind(font), styles, QFontDatabase.WritingSystem.Cyrillic in writing_systems, shape
    )


class FontCatalog(QObject):
    """The installed scalable families, measured a little at a time in the background; entries() finishes what is left."""

    def __init__(self):
        super().__init__()
        families = [
            family
            for family in QFontDatabase.families()
            if not family.startswith("@") and QFontDatabase.isSmoothlyScalable(family)
        ]
        self._order = sorted(families, key=str.casefold)
        self._pending = deque(self._order)
        self._measured: dict[str, FontEntry] = {}
        self._timer = QTimer(self)
        self._timer.setInterval(_SLICE_INTERVAL_MS)
        self._timer.timeout.connect(self._measure_slice)

    def warm_up(self) -> None:
        """Start measuring the families in short slices of the event loop."""
        if self._pending and not self._timer.isActive():
            self._timer.start()

    def entries(self) -> tuple[FontEntry, ...]:
        """Return every family by name, measuring the missing ones at once."""
        while self._pending:
            self._measure_next()
        self._timer.stop()
        return tuple(self._measured[family] for family in self._order)

    def find(self, family: str) -> FontEntry | None:
        """Return the entry of a family, None when it is not installed."""
        self.entries()
        return self._measured.get(family)

    def _measure_slice(self) -> None:
        deadline = time.perf_counter() + _SLICE_SECONDS
        while self._pending and time.perf_counter() < deadline:
            self._measure_next()
        if not self._pending:
            self._timer.stop()

    def _measure_next(self) -> None:
        family = self._pending.popleft()
        self._measured[family] = _entry(family)


@lru_cache(maxsize=1)
def font_catalog() -> FontCatalog:
    """Return the one catalog of the application; it exists once the application does."""
    return FontCatalog()


def font_distance(first: FontEntry, second: FontEntry) -> float:
    """Return how far two shapes are from each other: the smaller, the more alike."""
    return math.dist(first.shape, second.shape)
