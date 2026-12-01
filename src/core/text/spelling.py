"""Romanian spell checking of Latin words with the bundled Hunspell dictionary."""
import re
from itertools import product
from pathlib import Path

from spylls.hunspell import Dictionary

from core.state.json_state import JsonState

WORD_PATTERN = re.compile(r"[^\W\d_]+(?:[-’'][^\W\d_]+)*")
_LATIN_ONLY = re.compile(r"[A-Za-zĂÂÎȘȚŞŢăâîșțşţ’'-]+")
_CEDILLA_TO_COMMA = str.maketrans("şţŞŢ", "șțȘȚ")
_LETTER_VARIANTS = {"a": "aăâ", "ă": "ăâa", "â": "âîa", "i": "iî", "î": "îâi", "s": "sș", "t": "tț"}
_MAXIMUM_VARIABLE_LETTERS = 8
_MAXIMUM_SUGGESTIONS = 7
# Spellings used before the 1993 reform, and the same typed without diacritics.
_OLD_FORMS = {
    "sînt": "sunt", "sânt": "sunt", "sint": "sunt",
    "sîntem": "suntem", "sântem": "suntem", "sintem": "suntem",
    "sînteți": "sunteți", "sânteți": "sunteți", "sinteți": "sunteți", "sinteti": "sunteți",
}


def _match_case(word: str, model: str) -> str:
    if model.isupper() and len(model) > 1:
        return word.upper()
    return word[:1].upper() + word[1:] if model[:1].isupper() else word


class SpellChecker:
    """Checks words, suggests corrections and remembers the words the user added."""

    def __init__(self):
        self._dictionary: Dictionary | None = None
        self._words = JsonState("personal_words.json")
        self._ignored: set[str] = set()
        self._known: dict[str, bool] = {}

    @property
    def is_ready(self) -> bool:
        """True once the dictionary is loaded."""
        return self._dictionary is not None

    def load(self, base_path: Path) -> None:
        """Load base_path.aff and base_path.dic; takes about a second."""
        self._dictionary = Dictionary.from_files(str(base_path))

    def is_correct(self, word: str) -> bool:
        """True for a known word, and for anything that is not a Romanian Latin word."""
        if self._dictionary is None or len(word) < 2 or not _LATIN_ONLY.fullmatch(word):
            return True
        word = word.translate(_CEDILLA_TO_COMMA).replace("’", "'")
        if word.casefold() in self._ignored or word.casefold() in self._words.get("words", []):
            return True
        if word not in self._known:
            self._known[word] = self._dictionary.lookup(word.replace("'", "-")) or all(
                self._dictionary.lookup(part) for part in re.split(r"[-']", word) if part
            )
        return self._known[word]

    def autocorrection(self, word: str) -> str | None:
        """Return the only safe correction of an unknown word, None when there is doubt."""
        if self.is_correct(word):
            return None
        old = _OLD_FORMS.get(word.casefold())
        if old:
            return _match_case(old, word)
        variants = self._diacritic_variants(word)
        return variants[0] if len(variants) == 1 else None

    def suggestions(self, word: str) -> list[str]:
        """Return possible corrections, the most likely first."""
        if self._dictionary is None:
            return []
        found = dict.fromkeys(self._diacritic_variants(word))
        old = _OLD_FORMS.get(word.casefold())
        if old:
            found = {_match_case(old, word): None, **found}
        for suggestion in self._dictionary.suggest(word.translate(_CEDILLA_TO_COMMA)):
            if len(found) >= _MAXIMUM_SUGGESTIONS:
                break
            found.setdefault(suggestion)
        return list(found)[:_MAXIMUM_SUGGESTIONS]

    def add_word(self, word: str) -> None:
        """Remember a word as correct."""
        words = self._words.get("words", [])
        self._words.set("words", sorted({*words, word.casefold()}))

    def ignore_word(self, word: str) -> None:
        """Accept a word until the application closes."""
        self._ignored.add(word.casefold())

    def _diacritic_variants(self, word: str) -> list[str]:
        """Known words that differ from word only in diacritics."""
        lowered = word.lower().translate(_CEDILLA_TO_COMMA)
        choices = [_LETTER_VARIANTS.get(letter, letter) for letter in lowered]
        if sum(len(choice) > 1 for choice in choices) > _MAXIMUM_VARIABLE_LETTERS:
            return []
        variants = (_match_case("".join(letters), word) for letters in product(*choices))
        return [variant for variant in variants if variant.lower() != lowered and self.is_correct(variant)]


spell_checker = SpellChecker()
