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


def _ends_sentence(text: str) -> bool:
    """Return whether the last non-space character, before optional closing marks, ends a sentence."""
    text = text.rstrip()
    while text and text[-1] in _CLOSING_MARKS:
        text = text[:-1].rstrip()
    return bool(text) and text[-1] in _ENDINGS
