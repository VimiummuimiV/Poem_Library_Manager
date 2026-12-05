"""The capital letters of a poem title: ALL CAPITALS, or a capital first letter and small letters after it."""

UPPER = "upper"
SENTENCE = "sentence"


def change_case(text: str, mode: str) -> str:
    """Return the text in capitals (UPPER) or with a capital first letter only (SENTENCE); any other mode keeps it."""
    if mode == UPPER:
        return text.upper()
    if mode != SENTENCE:
        return text
    lowered = text.lower()
    for index, character in enumerate(lowered):
        if character.isalpha():  # a number or a quote in front keeps its place
            return lowered[:index] + character.upper() + lowered[index + 1:]
    return lowered


def next_case(text: str) -> str:
    """Return the mode of a toggle: small letters after capitals, capitals otherwise."""
    return SENTENCE if text.isupper() else UPPER
