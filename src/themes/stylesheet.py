"""The application stylesheet templates filled with the palette tokens."""

from functools import lru_cache
from pathlib import Path
from string import Template

from themes.palette import palette

_STYLES_DIRECTORY = Path(__file__).with_name("styles")


@lru_cache(maxsize=None)
def build_stylesheet(theme: str, dark_paper: bool) -> str:
    """Return every styles/*.qss template, in alphabetical order, filled for the theme."""
    tokens = palette(theme, dark_paper)
    return "\n".join(
        Template(path.read_text(encoding="utf-8")).substitute(tokens)
        for path in sorted(_STYLES_DIRECTORY.glob("*.qss"))
    )
