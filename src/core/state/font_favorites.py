"""The font families the user marked as favorite in the font picker."""

from core.state.json_state import JsonState

_state = JsonState("favorite_fonts.json")
_KEY = "families"


def favorite_fonts() -> set[str]:
    """Return the favorite families."""
    return set(_state.get(_KEY) or [])


def toggle_favorite(family: str) -> bool:
    """Add the family to the favorites or remove it; return whether it is a favorite now."""
    families = favorite_fonts()
    is_favorite = family not in families
    families.symmetric_difference_update({family})
    _state.set(_KEY, sorted(families, key=str.casefold))
    return is_favorite
