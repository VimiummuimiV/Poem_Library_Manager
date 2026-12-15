"""Color tokens of every theme; both themes have exactly the same keys."""

PALETTES = {
    "dark": {
        "accent": "#8b93ff",
        "accent_soft": "#2e3160",
        "sidebar_bg": "#17181c",
        "card_bg": "#23252b",
        "card_border": "#33353d",
        "hover_bg": "#2c2e36",
        "text_muted": "#9ba1ad",
        "icon": "#e1e5e9",
        "icon_disabled": "#5d626c",
        "duplicate": "#e3a93c",
        "duplicate_soft": "#463a1e",
        "spelling_error": "#e5484d",
        "spelling_tint": "#59ff4d55",
        "found_bg": "#6b5718",
        "found_text": "#ffffff",
        "desk_bg": "#101114",
        "paper_bg": "#1d1e23",
        "paper_border": "#3a3d46",
        "paper_text": "#e4e6ea",
        "paper_muted": "#9ba1ad",
        "selection_bg": "#4a55b5",
        "selection_text": "#ffffff",
        "success": "#5fcf8a",
        "diff_removed": "#5a2a2e",
        "diff_removed_current": "#a33f48",
        "diff_removed_character": "#d44b57",
        "diff_changed": "#5c4a1a",
        "diff_changed_current": "#a8841f",
        "diff_changed_character": "#d1a227",
        "diff_added": "#1e4a31",
        "diff_added_current": "#2f8a55",
        "diff_added_character": "#2fa862",
    },
    "light": {
        "accent": "#4f46e5",
        "accent_soft": "#dfe0ff",
        "sidebar_bg": "#eceef3",
        "card_bg": "#ffffff",
        "card_border": "#d9dce3",
        "hover_bg": "#e2e4ec",
        "text_muted": "#6b7280",
        "icon": "#494d53",
        "icon_disabled": "#b4b8c0",
        "duplicate": "#b7791f",
        "duplicate_soft": "#ffefc7",
        "spelling_error": "#d92d20",
        "spelling_tint": "#33ff2a2a",
        "found_bg": "#ffe27a",
        "found_text": "#101114",
        "desk_bg": "#d5d8df",
        "paper_bg": "#ffffff",
        "paper_border": "#b9bdc7",
        "paper_text": "#1d1f23",
        "paper_muted": "#6b7280",
        "selection_bg": "#b4d3ff",
        "selection_text": "#101114",
        "success": "#15803d",
        "diff_removed": "#ffd5d2",
        "diff_removed_current": "#f08a84",
        "diff_removed_character": "#ee5d55",
        "diff_changed": "#fff0c2",
        "diff_changed_current": "#f5d46a",
        "diff_changed_character": "#f0b429",
        "diff_added": "#c8efd3",
        "diff_added_current": "#7fd39a",
        "diff_added_character": "#3dba6c",
    },
}

# the paper of the dark theme when the user prefers white sheets
_WHITE_PAPER_KEYS = (
    "paper_bg",
    "paper_text",
    "paper_muted",
    "selection_bg",
    "selection_text",
    "found_bg",
    "found_text",
    "spelling_tint",
)


def palette(theme: str, dark_paper: bool) -> dict[str, str]:
    """Return the tokens of a theme; the dark theme can show white paper instead of dark."""
    tokens = PALETTES[theme]
    if theme == "dark" and not dark_paper:
        return {**tokens, **{key: PALETTES["light"][key] for key in _WHITE_PAPER_KEYS}}
    return tokens
