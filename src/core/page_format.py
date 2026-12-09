"""The page sizes shared by the sheets, the DOCX files and the exports, and the one chosen in the settings."""

from settings.config import config

DEFAULT_PAGE_SIZE = "A4"
PAGE_SIZES_MM = {
    "A4": (210.0, 297.0),
    "A5": (148.0, 210.0),
    "A6": (105.0, 148.0),
    "B5": (176.0, 250.0),
    "Letter": (215.9, 279.4),
}


def chosen_page_size() -> str:
    """The name of the page size of the settings; A4 when the setting holds something unknown."""
    name = config.get("page_size")
    return name if name in PAGE_SIZES_MM else DEFAULT_PAGE_SIZE


def chosen_page_mm() -> tuple[float, float]:
    """Width and height in millimeters of the page size of the settings."""
    return PAGE_SIZES_MM[chosen_page_size()]
