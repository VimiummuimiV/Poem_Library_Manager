"""Grouping poems that are the same text."""

from collections import defaultdict

from core.models import PoemOccurrence
from core.text.poem_text import is_generic_heading, normalize_poem


def build_groups(poems: list[PoemOccurrence]) -> list[list[PoemOccurrence]]:
    """One group per unique poem; group[0] is the copy that gets exported."""
    grouped: dict[str, list[PoemOccurrence]] = defaultdict(list)
    for poem in poems:
        grouped[normalize_poem(poem.text)].append(poem)
    for group in grouped.values():
        group.sort(key=lambda item: is_generic_heading(item.heading))
    return list(grouped.values())
