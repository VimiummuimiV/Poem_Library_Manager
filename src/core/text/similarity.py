"""Script- and diacritics-insensitive folding, used to find the same poem written differently."""
import unicodedata

from core.text.transliteration import cyrillic_to_latin

_MINIMUM_KEY_LENGTH = 20


def fold_text(text: str) -> str:
    """Return the text in Latin, lower case, without diacritics (â and î are the same letter)."""
    latin = cyrillic_to_latin(text).casefold().replace("â", "a").replace("î", "a")
    return "".join(character for character in unicodedata.normalize("NFKD", latin) if not unicodedata.combining(character))


def similarity_key(text: str) -> str:
    """Return the folded letters and digits of a poem, empty when the poem is too short to compare."""
    key = "".join(character for character in fold_text(text) if character.isalnum())
    return key if len(key) >= _MINIMUM_KEY_LENGTH else ""
