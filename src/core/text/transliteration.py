"""Romanian transliteration between Moldovan Cyrillic and Latin."""

import re
from itertools import combinations

from core.text.diacritics import CEDILLA_TO_COMMA
from core.text.rich_edit import Edit, apply_to_text
from core.text.spelling import spell_checker

_CYRILLIC_WORD = re.compile(r"[а-яёӂъ]+", re.IGNORECASE)
_LATIN_WORD = re.compile(r"[a-zăâîșț]+", re.IGNORECASE)

_CYRILLIC_SIMPLE = {
    "а": "a",
    "б": "b",
    "в": "v",
    "г": "g",
    "д": "d",
    "е": "e",
    "ё": "io",
    "ж": "j",
    "з": "z",
    "и": "i",
    "й": "i",
    "к": "c",
    "л": "l",
    "м": "m",
    "н": "n",
    "о": "o",
    "п": "p",
    "р": "r",
    "с": "s",
    "т": "t",
    "у": "u",
    "ф": "f",
    "х": "h",
    "ц": "ț",
    "ч": "c",
    "ш": "ș",
    "щ": "șt",
    "ъ": "",
    "ы": "î",
    "ь": "i",
    "э": "ă",
    "ю": "iu",
    "я": "ea",
    "ӂ": "g",
}
_CYRILLIC_VOWELS = ("а", "е", "и", "о", "у", "ы", "э", "ю", "я")
_SOFT_CYRILLIC_VOWELS = ("е", "и")
_CYRILLIC_EXCEPTIONS = {"сынт": "sunt", "сынтем": "suntem", "сынтець": "sunteți"}
_HIATUS_BEFORE_E = ("а", "э", "о", "у", "ы", "е")
_BACK_CONSONANTS = ("к", "г")
_MAXIMUM_UNSURE_LETTERS = 6

_LATIN_SIMPLE = {
    "a": "а",
    "b": "б",
    "c": "к",
    "d": "д",
    "e": "е",
    "f": "ф",
    "g": "г",
    "h": "х",
    "i": "и",
    "j": "ж",
    "k": "к",
    "l": "л",
    "m": "м",
    "n": "н",
    "o": "о",
    "p": "п",
    "q": "к",
    "r": "р",
    "s": "с",
    "t": "т",
    "u": "у",
    "v": "в",
    "w": "в",
    "x": "кс",
    "y": "и",
    "z": "з",
    "ă": "э",
    "â": "ы",
    "î": "ы",
    "ș": "ш",
    "ț": "ц",
}
_LATIN_VOWELS = "aeiouăâî"
_SOFT_LATIN_VOWELS = ("e", "i")
_SILENT_I_FOLLOWERS = ("a", "o", "u", "ă")


def _match_case(converted: str, word: str, index: int) -> str:
    """Give a converted chunk the case of the source letter at index."""
    if word[index].islower():
        return converted
    if word.isupper() and len(word) > 1:
        return converted.upper()
    return converted[:1].upper() + converted[1:]


def _match_word_case(converted: str, word: str) -> str:
    if word.isupper():
        return converted.upper()
    return converted.capitalize() if word[0].isupper() else converted


def _is_unsure(lower: str, index: int) -> bool:
    """True for a letter the Cyrillic spelling leaves open.

    ж is j or a soft g, ы is î or â, е after a vowel is e or ie, я after к or г is ea or ia,
    ч and ӂ before а are cea or cia and gea or gia, кс is cs or x.
    """
    letter = lower[index]
    before = lower[index - 1] if index else ""
    after = lower[index + 1] if index + 1 < len(lower) else ""
    return (
        letter in ("ж", "ы")
        or (letter == "е" and before in _HIATUS_BEFORE_E)
        or (letter == "я" and before in _BACK_CONSONANTS)
        or (letter in ("ч", "ӂ") and after == "а")
        or (letter == "к" and after == "с")
    )


def _other_reading(letter: str, before: str, after: str) -> str:
    """Return the second reading of an unsure letter; for к it is the x that takes the с after it."""
    if letter == "ж":
        return _cyrillic_letter("ӂ", before, after)
    if letter == "ы":
        return "â" if not before or not after else "î"
    return {"е": "ie", "я": "ia", "ч": "ci", "ӂ": "gi", "к": "x"}[letter]


def _cyrillic_letter(letter: str, before: str, after: str, other_reading: bool = False) -> str:
    if other_reading:
        return _other_reading(letter, before, after)
    if letter == "ы":
        return "î" if not before or not after else "â"
    if letter == "к" and (after in _SOFT_CYRILLIC_VOWELS or after == "я"):
        return "ch"
    if letter == "г" and (after in _SOFT_CYRILLIC_VOWELS or after == "я"):
        return "gh"
    if letter == "ӂ":
        if after == "а":
            return "ge"
        return "g" if after in _SOFT_CYRILLIC_VOWELS or after == "я" else "gi"
    if letter == "ч" and after == "а":
        return "ce"
    if letter == "ч" and after in ("о", "у"):
        return "ci"
    if letter == "я" and (not before or before in _CYRILLIC_VOWELS):
        return "ia"
    return _CYRILLIC_SIMPLE.get(letter, letter)


def _convert_letters(word: str, other_readings: tuple[int, ...] = ()) -> str:
    """Convert the letters of a word; the letters at other_readings are read their second way."""
    lower = word.lower()
    converted = []
    index = 0
    while index < len(lower):
        before = lower[index - 1] if index else ""
        after = lower[index + 1] if index + 1 < len(lower) else ""
        reading = _cyrillic_letter(lower[index], before, after, index in other_readings)
        converted.append(_match_case(reading, word, index))
        index += 2 if reading == "x" else 1  # the x of кс takes both letters
    return "".join(converted)


def _convert_cyrillic_word(word: str) -> str:
    """Convert a word; where its spelling is open, the reading that makes a dictionary word wins, the first one
    otherwise.
    """
    lower = word.lower()
    if lower in _CYRILLIC_EXCEPTIONS:
        return _match_word_case(_CYRILLIC_EXCEPTIONS[lower], word)
    literal = _convert_letters(word)
    unsure = [index for index in range(len(lower)) if _is_unsure(lower, index)]
    if not unsure or len(unsure) > _MAXIMUM_UNSURE_LETTERS or spell_checker.is_correct(literal):
        return literal
    for count in range(1, len(unsure) + 1):
        for chosen in combinations(unsure, count):
            candidate = _convert_letters(word, chosen)
            if spell_checker.is_correct(candidate):
                return candidate
    return literal


def latin_edits(text: str) -> list[Edit]:
    """Edits that turn Moldovan Cyrillic words into modern Romanian Latin (â inside words, î at the edges)."""
    return [(*match.span(), _convert_cyrillic_word(match.group())) for match in _CYRILLIC_WORD.finditer(text)]


def cyrillic_to_latin(text: str) -> str:
    """Convert the Cyrillic words of a text to Latin."""
    return apply_to_text(text, latin_edits)


def _is_latin_vowel(character: str) -> bool:
    return bool(character) and character in _LATIN_VOWELS


def _final_i(word: str, before: str) -> str:
    """The word-final i: a glide after a vowel, a soft sign after t-comma or in longer words."""
    if _is_latin_vowel(before):
        return "й"
    if before == "ț" or any(_is_latin_vowel(character) for character in word[:-1]):
        return "ь"
    return "и"


def _latin_chunk(word: str, index: int) -> tuple[str, int]:
    """Return the Cyrillic text for the letters at index and how many letters it consumed."""
    letter = word[index]
    before = word[index - 1] if index else ""
    after = word[index + 1] if index + 1 < len(word) else ""
    third = word[index + 2] if index + 2 < len(word) else ""

    if letter == "c":
        if after == "h" and third in _SOFT_LATIN_VOWELS:
            return "к", 2
        if after == "i" and third in _SILENT_I_FOLLOWERS:
            return "ч", 2
        return ("ч", 1) if after in _SOFT_LATIN_VOWELS else ("к", 1)
    if letter == "g":
        if after == "h" and third in _SOFT_LATIN_VOWELS:
            return "г", 2
        if after == "i" and third in _SILENT_I_FOLLOWERS:
            return "ӂ", 2
        return ("ӂ", 1) if after in _SOFT_LATIN_VOWELS else ("г", 1)
    if letter == "e" and after == "a" and before and not _is_latin_vowel(before):
        return "я", 2
    if letter == "i" and after == "e" and _is_latin_vowel(before):
        return "е", 2  # е after a vowel already reads ie
    if letter == "i" and after in ("a", "u") and (not before or _is_latin_vowel(before)):
        return ("я" if after == "a" else "ю"), 2
    if letter == "i" and not after:
        return _final_i(word, before), 1
    return _LATIN_SIMPLE.get(letter, letter), 1


def _convert_latin_word(word: str) -> str:
    lower = word.lower()
    for cyrillic, latin in _CYRILLIC_EXCEPTIONS.items():
        if lower == latin:
            return _match_word_case(cyrillic, word)
    converted = []
    index = 0
    while index < len(lower):
        chunk, length = _latin_chunk(lower, index)
        converted.append(_match_case(chunk, word, index))
        index += length
    return "".join(converted)


def cyrillic_edits(text: str) -> list[Edit]:
    """Edits that turn Romanian Latin words into Moldovan Cyrillic; the final i and sunt-forms are heuristic."""
    words = _LATIN_WORD.finditer(text.translate(CEDILLA_TO_COMMA))
    return [(*match.span(), _convert_latin_word(match.group())) for match in words]
