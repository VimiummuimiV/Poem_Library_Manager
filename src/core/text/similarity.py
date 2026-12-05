"""Script- and diacritics-insensitive folding, used to find the same poem written differently."""
import re
import unicodedata

from core.text.transliteration import cyrillic_to_latin

_MINIMUM_KEY_LENGTH = 20
_OLD_BE_FORMS = re.compile(r"\bsint(?=(em|eti)?\b)")
# sounds the two scripts (and older editions) spell differently
_SPELLING_VARIANTS = (("gh", "g"), ("ch", "c"), ("ea", "ia"), ("ie", "e"))
_REPEATED_LETTER = re.compile(r"(.)\1+")


def _lower_latin(text: str) -> str:
    return cyrillic_to_latin(text).casefold()


def _without_diacritics(latin: str) -> str:
    return "".join(character for character in unicodedata.normalize("NFKD", latin) if not unicodedata.combining(character))


def _old_and_new_spelling(latin: str) -> str:
    return _without_diacritics(latin.replace("â", "a").replace("î", "a"))


def fold_text(text: str) -> str:
    """Return the text in Latin, lower case, without diacritics (â and î are the same letter)."""
    return _old_and_new_spelling(_lower_latin(text))


def search_forms(word: str) -> tuple[str, str]:
    """Return the folded word, and the word as typed without diacritics, where î is i."""
    latin = _lower_latin(word)
    return _old_and_new_spelling(latin), _without_diacritics(latin)


def similarity_key(text: str) -> str:
    """Return only the folded letters of a poem, empty when the poem is too short to compare."""
    folded = _OLD_BE_FORMS.sub("sunt", fold_text(text))
    key = "".join(character for character in folded if character.isalpha())
    for spelling, common in _SPELLING_VARIANTS:
        key = key.replace(spelling, common)
    key = _REPEATED_LETTER.sub(r"\1", key)
    return key if len(key) >= _MINIMUM_KEY_LENGTH else ""
