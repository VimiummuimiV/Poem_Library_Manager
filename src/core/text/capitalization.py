"""Automatic capitalization at sentence, paragraph and verse line starts."""

CAPITALIZE_OFF = "off"
CAPITALIZE_SENTENCES = "sentences"
CAPITALIZE_PARAGRAPHS = "paragraphs"
CAPITALIZE_LINES = "lines"

_ENDINGS = ".!?…"
_CLOSING_MARKS = "»”\"'’)]}»”„«"


def should_capitalize(
    before: str,
    previous_paragraph: str | None,
    mode: str,
    *,
    paragraph_start: bool = False,
    line_start: bool = False,
) -> bool:
    """Return whether the next typed letter starts a sentence, paragraph or poem line in this mode."""
    if mode == CAPITALIZE_OFF:
        return False
    if mode == CAPITALIZE_LINES and line_start:
        return True
    if paragraph_start:
        if previous_paragraph is None:
            return True
        if mode in (CAPITALIZE_PARAGRAPHS, CAPITALIZE_LINES):
            return True
        return _ends_sentence(previous_paragraph)
    return _ends_sentence(before)


def capitalization_edits(text: str, previous_paragraph: str | None, mode: str) -> list[tuple[int, int, str]]:
    """Return uppercase edits for an existing line using the live typing capitalization rules."""
    if not text or mode == CAPITALIZE_OFF:
        return []
    edits = []
    first_letter = next((index for index, character in enumerate(text) if character.isalpha()), None)
    if first_letter is not None and should_capitalize("", previous_paragraph, mode, paragraph_start=True):
        capital = text[first_letter].upper()
        if capital != text[first_letter]:
            edits.append((first_letter, first_letter + 1, capital))

    sentence_ended = False
    for index, character in enumerate(text):
        if character.isalpha():
            if sentence_ended and index != first_letter:
                capital = character.upper()
                if capital != character:
                    edits.append((index, index + 1, capital))
            sentence_ended = False
        elif character in _ENDINGS:
            sentence_ended = True
        elif not sentence_ended or character not in _CLOSING_MARKS and not character.isspace():
            sentence_ended = False
    return edits


def _ends_sentence(text: str) -> bool:
    """Return whether the last non-space character, before optional closing marks, ends a sentence."""
    text = text.rstrip()
    while text and text[-1] in _CLOSING_MARKS:
        text = text[:-1].rstrip()
    return bool(text) and text[-1] in _ENDINGS
