"""Latin and Cyrillic letters that look the same: a word typed with both is put into one script."""

import re

from core.text.rich_edit import Edit

_LATIN_TWINS = "aceopxyABCEHKMOPTXYăĂ"
_CYRILLIC_TWINS = "асеорхуАВСЕНКМОРТХУӑӐ"
_TO_LATIN = str.maketrans(_CYRILLIC_TWINS, _LATIN_TWINS)
_TO_CYRILLIC = str.maketrans(_LATIN_TWINS, _CYRILLIC_TWINS)
_LATIN_LETTER = re.compile(r"[A-Za-zĂÂÎȘȚŞŢăâîșțşţ]")
_CYRILLIC_LETTER = re.compile(r"[Ѐ-ӿ]")
_LETTERS = re.compile(r"[^\W\d_]+")


def has_mixed_scripts(word: str) -> bool:
    """True when the word holds both Latin and Cyrillic letters."""
    return bool(_LATIN_LETTER.search(word) and _CYRILLIC_LETTER.search(word))


def unmixed(word: str) -> str | None:
    """Return a mixed word in one script, None when it is not mixed or a letter has no twin."""
    if not has_mixed_scripts(word):
        return None
    latin, cyrillic = _LATIN_LETTER.findall(word), _CYRILLIC_LETTER.findall(word)
    can_be_latin = all(letter in _CYRILLIC_TWINS for letter in cyrillic)
    can_be_cyrillic = all(letter in _LATIN_TWINS for letter in latin)
    if can_be_latin and (not can_be_cyrillic or len(latin) >= len(cyrillic)):
        return word.translate(_TO_LATIN)
    return word.translate(_TO_CYRILLIC) if can_be_cyrillic else None


def homoglyph_edits(text: str) -> list[Edit]:
    """Edits that remove look-alike letters of the other script, in mixed words and in whole words.

    A word made of look-alikes only (a Cyrillic «о» among Latin words) follows the script the rest of the text
    surely has: one with letters that have no twin.
    """
    surely_latin = any(letter not in _LATIN_TWINS for letter in _LATIN_LETTER.findall(text))
    surely_cyrillic = any(letter not in _CYRILLIC_TWINS for letter in _CYRILLIC_LETTER.findall(text))
    edits = []
    for match in _LETTERS.finditer(text):
        word = match.group()
        fixed = unmixed(word)
        if fixed is None and surely_latin != surely_cyrillic:
            twins, table = (_CYRILLIC_TWINS, _TO_LATIN) if surely_latin else (_LATIN_TWINS, _TO_CYRILLIC)
            if all(letter in twins for letter in word):
                fixed = word.translate(table)
        if fixed and fixed != word:
            edits.append((match.start(), match.end(), fixed))
    return edits
