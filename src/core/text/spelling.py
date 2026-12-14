"""Romanian spell checking of Latin words with the bundled Hunspell dictionary."""

import gc
import re
import threading
from collections.abc import Callable, Iterable
from itertools import islice, product
from pathlib import Path

from spylls.hunspell import Dictionary

from core.storage.word_files import read_words, words_stamps, write_words
from core.text.diacritics import CEDILLA_TO_COMMA
from core.text.homoglyphs import has_mixed_scripts, unmixed
from core.text.rich_edit import Edit

WORD_PATTERN = re.compile(r"[^\W\d_]+(?:[-’'][^\W\d_]+)*")
WORD_SEPARATORS = " .,!?:;…»”)\"-\r"
_LATIN_ONLY = re.compile(r"[A-Za-zĂÂÎȘȚŞŢăâîșțşţ’'-]+")
_LETTER_VARIANTS = {"a": "aăâ", "ă": "ăâa", "â": "âîa", "i": "iîâ", "î": "îâi", "s": "sș", "t": "tț"}
# a part after a hyphen that begins with n or m and a consonant lost its î: s-a-ncins, a-ncercat
_ELIDED_START = re.compile(r"(?<=[-'])(?=[nmNM][^\W\d_aeiouyăâîAEIOUYĂÂÎ])")
_MAXIMUM_VARIABLE_LETTERS = 8
_SYNCHRONOUS_VARIABLE_LETTERS = 4
_MAXIMUM_SUGGESTIONS = 7
_LOAD_TIMEOUT_SECONDS = 10
# frequent words that are valid without their diacritics too, yet in Romanian text always carry them
_ALWAYS_WITH_DIACRITICS = {"si": "și", "in": "în"}
# Spellings used before the 1993 reform, and the same typed without diacritics.
_OLD_FORMS = {
    "sînt": "sunt",
    "sânt": "sunt",
    "sint": "sunt",
    "sîntem": "suntem",
    "sântem": "suntem",
    "sintem": "suntem",
    "sînteți": "sunteți",
    "sânteți": "sunteți",
    "sinteți": "sunteți",
    "sinteti": "sunteți",
}


def _normalized(word: str) -> str:
    return word.translate(CEDILLA_TO_COMMA).replace("’", "'")


def _restored_i(match: re.Match) -> str:
    return "Î" if match.string[match.end() :][:2].isupper() else "î"


def _follows_modern_rule(word: str, is_word: Callable[[str], bool]) -> bool:
    """The 1993 rule: î opens or closes a word or compound part; â stays inside it."""
    for part in re.split(r"[-'’]", word.lower()):
        for index, character in enumerate(part):
            at_edge = index == 0 or index == len(part) - 1
            if character == "â" and at_edge:
                return False
            if character == "î" and not at_edge and not is_word(part[index:]):
                return False
    return True


def _match_case(word: str, model: str) -> str:
    parts = re.split(r"([-’'])", word)
    models = re.split(r"([-’'])", model)
    matched = []
    for part, source in zip(parts, models):
        if not part or part in "-’'":
            matched.append(part)
        elif source.isupper():
            matched.append(part.upper())
        elif source[:1].isupper():
            matched.append(part[:1].upper() + part[1:])
        else:
            matched.append(part)
    return "".join(matched)


class SpellChecker:
    """Checks words, suggests corrections and remembers the words the user added."""

    def __init__(self):
        self._dictionary: Dictionary | None = None
        self.base_path: Path | None = None  # where the dictionary was loaded from, for a process that loads it too
        self._library: Path | None = None  # the added words lie in its folder
        self._words_stamps: dict = {}
        self._added: set[str] = set()
        self._ignored: set[str] = set()
        self.accepted_version = 0  # grows when the accepted words change, for what is counted from them
        self._suggestion_cache: dict[str, list[str]] = {}
        self._quick_suggestion_cache: dict[str, tuple[int, list[str]]] = {}
        self._known: dict[str, bool] = {}
        self._autocorrections: dict[str, str | None] = {}
        self._index_lookup_pending = False
        self._loaded = threading.Event()

    @property
    def is_ready(self) -> bool:
        """True once the dictionary is loaded."""
        return self._dictionary is not None

    def load(self, base_path: Path) -> None:
        """Load base_path.aff and base_path.dic; takes about a second."""
        gc.disable()  # millions of objects are made and kept: collecting while they are made only stalls the window
        try:
            self._dictionary = Dictionary.from_files(str(base_path))
            self.base_path = base_path
            self._quick_suggestion_cache.clear()
        finally:
            gc.enable()
            gc.freeze()  # later collections skip the dictionary, which is never freed
            self._loaded.set()

    def wait_until_loaded(self) -> None:
        """Block the calling thread until the dictionary is loaded, or failed to load."""
        self._loaded.wait(_LOAD_TIMEOUT_SECONDS)

    def set_index_lookup_pending(self, pending: bool) -> None:
        """Defer uncached spelling checks while the index fills the dictionary cache."""
        self._index_lookup_pending = pending

    def is_correct(self, word: str) -> bool:
        """True for a known word, a word the user accepted, and anything that is not a Romanian Latin word."""
        return not self.is_unknown(word) or self.is_accepted(word)

    def is_unknown(self, word: str) -> bool:
        """True when the dictionary does not know a Romanian Latin word; the words of the user are not considered."""
        if self._dictionary is None or len(word) < 2 or not _LATIN_ONLY.fullmatch(word):
            return self._dictionary is not None and has_mixed_scripts(word)
        return not self._is_known(_normalized(word))

    def _is_known(self, word: str) -> bool:
        """True when the dictionary knows the normalized word; each word is looked up once."""
        if word not in self._known:
            self._known[word] = self._dictionary_knows(word)
        return self._known[word]

    def _is_cached_unknown(self, word: str) -> bool:
        """True only when a cached lookup says the word is unknown, without searching the dictionary."""
        if self._dictionary is None:
            return False
        if len(word) < 2 or not _LATIN_ONLY.fullmatch(word):
            return has_mixed_scripts(word)
        return self._known.get(_normalized(word)) is False

    def known_words(self, words: Iterable[str]) -> dict[str, bool]:
        """Look the Romanian Latin words up and return them normalized, with whether the dictionary knows them.

        The result is what another process learns, so it need not look the words up again.
        """
        known = {}
        for word in words:
            if self._dictionary is not None and len(word) >= 2 and _LATIN_ONLY.fullmatch(word):
                normalized = _normalized(word)
                known[normalized] = self._is_known(normalized)
        return known

    def learn(self, known: dict[str, bool]) -> None:
        """Take over the lookups another process made with `known_words`."""
        self._known.update(known)

    def _dictionary_knows(self, word: str) -> bool:
        """True when the dictionary knows the normalized word; a failed lookup is slow, so none is made twice."""
        restored = _ELIDED_START.sub(_restored_i, word)
        return self._lookup(word) or (restored != word and self._lookup(restored))

    def _lookup(self, word: str) -> bool:
        """True when the dictionary knows the word, or every part of it between hyphens."""
        dictionary_word = word.replace("'", "-")
        if self._dictionary.lookup(dictionary_word):
            return True
        parts = [part for part in re.split(r"[-']", word) if part]
        return parts != [dictionary_word] and all(self._dictionary.lookup(part) for part in parts)

    def is_accepted(self, word: str) -> bool:
        """True for a word the user added to the dictionary or skipped."""
        folded = _normalized(word).casefold()
        return folded in self._ignored or folded in self._added

    def autocorrection_before(self, text: str) -> tuple[int, int, str] | None:
        """Return the correction and its range when text ends with one complete word."""
        match = next((found for found in WORD_PATTERN.finditer(text) if found.end() == len(text)), None)
        if match is None:
            return None
        correction = self.autocorrection(match.group())
        return (match.start(), match.end(), correction) if correction else None

    def autocorrection(self, word: str) -> str | None:
        """Return the only safe correction of an unknown word, None when there is doubt."""
        if self.is_correct(word):
            return None
        if has_mixed_scripts(word):
            return unmixed(word)
        if word not in self._autocorrections:
            correction = self._unique_correction(word)
            if correction is None and re.search(r"[-’']", word):
                parts = re.split(r"([-’'])", word)
                changed = False
                for index, part in enumerate(parts):
                    if not part or part in "-’'" or self.is_correct(part):
                        continue
                    part_correction = self._unique_correction(part)
                    if part_correction:
                        parts[index] = part_correction
                        changed = True
                correction = "".join(parts) if changed else None
            self._autocorrections[word] = correction
        return self._autocorrections[word]

    def _unique_correction(self, word: str) -> str | None:
        """Return a correction only when the dictionary leaves one possible spelling."""
        old = _OLD_FORMS.get(word.casefold())
        if old:
            return _match_case(old, word)
        variants = self._diacritic_variants(word)
        return variants[0] if len(variants) == 1 else None

    def quick_suggestions(self, word: str) -> list[str]:
        """Return the corrections that need no search of the dictionary: the old form and the diacritic variants."""
        if self._dictionary is None:
            return []
        version = self.accepted_version
        cached = self._quick_suggestion_cache.get(word)
        if cached is not None and cached[0] == version:
            return cached[1]
        if has_mixed_scripts(word):
            fixed = unmixed(word)
            suggestions = [fixed] if fixed else []
        else:
            found = dict.fromkeys(self._diacritic_variants(word))
            old = _OLD_FORMS.get(word.casefold())
            if old:
                found = {_match_case(old, word): None, **found}
            suggestions = list(found)[:_MAXIMUM_SUGGESTIONS]
        if version == self.accepted_version:
            self._quick_suggestion_cache[word] = version, suggestions
        return suggestions

    def quick_suggestions_are_fast(self, word: str) -> bool:
        """True when quick suggestions are small enough to finish synchronously."""
        if has_mixed_scripts(word):
            return True
        lowered = word.lower().translate(CEDILLA_TO_COMMA)
        variable_letters = sum(len(_LETTER_VARIANTS.get(letter, letter)) > 1 for letter in lowered)
        return variable_letters <= _SYNCHRONOUS_VARIABLE_LETTERS or variable_letters > _MAXIMUM_VARIABLE_LETTERS

    def dictionary_suggestions(self, word: str) -> list[str]:
        """Return what the dictionary suggests: a fraction of a second to a second, so ask for it in the background."""
        if self._dictionary is None:
            return []
        if word not in self._suggestion_cache:
            suggestions = self._dictionary.suggest(word.translate(CEDILLA_TO_COMMA))
            self._suggestion_cache[word] = list(islice(suggestions, _MAXIMUM_SUGGESTIONS))
        return self._suggestion_cache[word]

    def use_library(self, root: Path) -> None:
        """Take the added words of a library folder; words added from now on are written there."""
        self._library = root
        self.reload_words()

    def reload_words(self) -> bool:
        """Read the added words again when a word file was written; True when the words changed."""
        if self._library is None:
            return False
        stamps = words_stamps(self._library)
        if stamps == self._words_stamps:
            return False
        self._words_stamps = stamps
        words = read_words(self._library)
        if words == self._added:
            return False
        self._added = words
        self._forget_accepted()
        return True

    def add_word(self, word: str) -> None:
        """Remember a word as correct."""
        self.add_words([word])

    def add_words(self, words: list[str]) -> None:
        """Remember several words as correct."""
        added = {word.casefold() for word in words}
        if self._library is not None:
            write_words(self._library, added)
        self._added |= added
        self._forget_accepted()

    def ignore_word(self, word: str) -> None:
        """Accept a word until the application closes."""
        self._ignored.add(word.casefold())
        self._forget_accepted()

    def _forget_accepted(self) -> None:
        """Drop what was worked out with the accepted words of before."""
        self.accepted_version += 1
        self._quick_suggestion_cache.clear()
        self._autocorrections.clear()

    def _diacritic_variants(self, word: str) -> list[str]:
        """Known words that differ from word only in diacritics."""
        lowered = word.lower().translate(CEDILLA_TO_COMMA)
        choices = [_LETTER_VARIANTS.get(letter, letter) for letter in lowered]
        if sum(len(choice) > 1 for choice in choices) > _MAXIMUM_VARIABLE_LETTERS:
            return []
        variants = (_match_case("".join(letters), word) for letters in product(*choices))
        known = [variant for variant in variants if variant.lower() != lowered and self._is_known_variant(variant)]
        # When the dictionary accepts several spellings, prefer the one that follows the current rule.
        if len(known) < 2:
            return known
        compound_parts: dict[str, bool] = {}

        def is_word(part: str) -> bool:
            if part not in compound_parts:
                compound_parts[part] = self._dictionary.lookup(part)
            return compound_parts[part]

        preferred = [variant for variant in known if _follows_modern_rule(variant, is_word)]
        return preferred or known

    def _is_known_variant(self, variant: str) -> bool:
        """True for a variant the dictionary or the user knows; the many wrong variants stay out of the cache of words.
        """
        normalized = _normalized(variant)
        known = self._known.get(normalized)
        return (self._dictionary_knows(normalized) if known is None else known) or self.is_accepted(variant)

    def restore_edits(self, text: str) -> list[Edit]:
        """Edits that give the Romanian letters to words typed without them, where only one spelling fits."""
        edits = []
        for match in WORD_PATTERN.finditer(text):
            word = match.group()
            always = _ALWAYS_WITH_DIACRITICS.get(word.casefold())
            fixed = _match_case(always, word) if always else self.autocorrection(word)
            if fixed:
                edits.append((match.start(), match.end(), fixed))
        return edits

    def misspelled_spans(self, text: str) -> list[tuple[int, int]]:
        """Return the (start, end) of every misspelled word of the text."""
        if self._index_lookup_pending:
            return [
                match.span()
                for match in WORD_PATTERN.finditer(text)
                if self._is_cached_unknown(match.group()) and not self.is_accepted(match.group())
            ]
        return [match.span() for match in WORD_PATTERN.finditer(text) if not self.is_correct(match.group())]


spell_checker = SpellChecker()
