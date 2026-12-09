"""Choosing the diacritic for a typed letter: Romanian Latin (â and î are one sound, so both belong to i), and the
Moldovan ӂ for a Cyrillic ж.
"""

import re

CEDILLA_TO_COMMA = str.maketrans("şţŞŢ", "șțȘȚ")
_VARIANTS = {"a": ("ă", "â"), "i": ("î", "â"), "s": ("ș",), "t": ("ț",), "ж": ("ӂ",)}
_BASE_LETTER = {"ă": "a", "â": "a", "î": "i", "ș": "s", "ț": "t", "ş": "s", "ţ": "t", "ӂ": "ж"}
_NASAL_CLUSTER = re.compile(r"[nm][bcdfghjklmnpqrstvwxzșț]")


def _ordered_variants(base: str, before_letter: str, following: str) -> tuple[str, ...]:
    """Return the variants of a letter, the most likely first."""
    variants = _VARIANTS.get(base, ())
    if base == "i":  # â stands only inside a word
        return variants if before_letter.isalpha() and following[:1].isalpha() else variants[:1]
    if base != "a":
        return variants
    if not before_letter.isalpha():
        return variants[:1]
    return variants[::-1] if _NASAL_CLUSTER.match(following) else variants


def letter_replacements(character: str) -> list[str]:
    """Return the other forms of a letter that has special ones (a: ă â; i: î â; t: ț; ж: ӂ), empty for any other."""
    lowered = character.lower()
    base = _BASE_LETTER.get(lowered, lowered)
    if base not in _VARIANTS:
        return []
    forms = [form for form in (*_VARIANTS[base], base) if form != lowered]
    if lowered == "â":
        forms.append("î")  # the same sound as â
    return [form.upper() if character.isupper() else form for form in forms]


def diacritic_origin(character: str) -> str:
    """Return the plain letter a cycle of this character starts from (a for ă, i for î)."""
    lowered = character.lower()
    return _BASE_LETTER.get(lowered, lowered)


def next_diacritic_variant(before: str, following: str = "", origin: str = "") -> str | None:
    """Return the replacement for the last letter of before (cycling through its
    variants, ending at the plain letter), or None.

    origin is the plain letter the cycle began with when this press continues one (i gives î, â and i again),
    else empty.
    """
    if not before:
        return None
    character = before[-1]
    lowered = character.lower()
    base = origin or diacritic_origin(character)
    previous = before[-2] if len(before) > 1 else ""
    variants = _ordered_variants(base, previous, following.lower())
    if not variants:
        return None
    cycle = (*variants, base)
    replacement = cycle[(cycle.index(lowered) + 1) % len(cycle)] if lowered in cycle else cycle[0]
    return replacement.upper() if character.isupper() else replacement
