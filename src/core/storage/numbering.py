"""The order of the poems in a folder, kept as a number in front of the file name: "3. Title"."""
import re
from dataclasses import replace
from pathlib import Path

from core.models import PoemDocument
from core.storage.library_files import is_poem_file
from core.storage.poem_files import read_poem, write_poem
from core.text.poem_text import file_stem
from helpers.files import natural_key, unique_path

_NUMBERED = re.compile(r"^(\d{1,4})[.)]\s*(.*)$")
_TEMPORARY_PREFIX = "~renumber"

Moves = list[tuple[Path, Path]]


def split_number(stem: str) -> tuple[int | None, str]:
    """Split a file name into its number (None without one) and the rest."""
    match = _NUMBERED.match(stem)
    if match is None:
        return None, stem
    return int(match.group(1)), match.group(2)


def numbered_stem(number: int | None, name: str) -> str:
    """Return the file name with the number in front, without one for None."""
    return name if number is None else f"{number}. {name}"


def title_for_name(title: str, stem: str) -> str:
    """Return the title that goes with a file name: the name, with a number only where the title had one."""
    number, name = split_number(stem)
    return name if split_number(title)[0] is None else numbered_stem(number, name)


def retitle_to_name(path: Path) -> PoemDocument | None:
    """Give the poem the title of its file name; returns the poem, None when its title already fits."""
    poem = read_poem(path)
    title = title_for_name(poem.title, path.stem)
    if title == poem.title or file_stem(poem.title, poem.body) == path.stem:
        return None
    poem = replace(poem, title=title)
    write_poem(path, poem)
    return poem


def ordered_poems(folder: Path) -> list[Path]:
    """Return the poems of one folder in the order of the tree."""
    return sorted((path for path in folder.iterdir() if is_poem_file(path)), key=lambda path: natural_key(path.name))


def taken_numbers(folder: Path, ignored: Path | None = None) -> dict[int, Path]:
    """Return the numbers in use in a folder, each with the first file that has it."""
    taken: dict[int, Path] = {}
    for path in ordered_poems(folder):
        number = split_number(path.stem)[0]
        if number is not None and path != ignored:
            taken.setdefault(number, path)
    return taken


def next_number(folder: Path, ignored: Path | None = None) -> int:
    """Return the number after the highest one in use."""
    return max(taken_numbers(folder, ignored), default=0) + 1


def free_numbers(folder: Path, ignored: Path | None = None) -> list[int]:
    """Return the unused numbers: the next one first, then the gaps."""
    taken = taken_numbers(folder, ignored)
    last = next_number(folder, ignored)
    return [last, *(number for number in range(1, last) if number not in taken)]


def stem_keeping_number(path: Path, wanted_stem: str) -> str:
    """Return the new name of a file renamed after its title: it keeps its place and never takes a used number."""
    number, name = split_number(wanted_stem)
    current = split_number(path.stem)[0]
    if number is None or number in taken_numbers(path.parent, path):
        number = current
    return numbered_stem(number, name)


def numbers_to_insert(path: Path, number: int) -> dict[Path, int]:
    """Give path the number; the files from that number up to the first gap move one further."""
    others: dict[int, list[Path]] = {}
    for other in ordered_poems(path.parent):
        value = split_number(other.stem)[0]
        if value is not None and other != path:
            others.setdefault(value, []).append(other)
    numbers: dict[Path, int] = {path: number}
    current = number
    while current in others:
        numbers.update(dict.fromkeys(others[current], current + 1))
        current += 1
    return numbers


def numbers_to_exchange(path: Path, number: int) -> dict[Path, int | None]:
    """Give path the number; the file that had it takes the old number of path (or none)."""
    numbers: dict[Path, int | None] = {path: number}
    occupant = taken_numbers(path.parent, path).get(number)
    if occupant is not None:
        numbers[occupant] = split_number(path.stem)[0]
    return numbers


def numbers_to_swap(path: Path, step: int) -> dict[Path, int]:
    """Swap the numbers of path and its neighbour above (step -1) or below (step 1)."""
    numbered = [item for item in ordered_poems(path.parent) if split_number(item.stem)[0] is not None]
    if path not in numbered:
        return {}
    position = numbered.index(path) + step
    if not 0 <= position < len(numbered):
        return {}
    neighbour = numbered[position]
    return {path: split_number(neighbour.stem)[0], neighbour: split_number(path.stem)[0]}


def apply_numbers(numbers: dict[Path, int | None]) -> Moves:
    """Rename the files to their new numbers (None removes one); returns the (old, new) paths.

    Every file first gets a temporary name, so files can exchange names.
    """
    changes = [
        (path, numbered_stem(number, split_number(path.stem)[1]))
        for path, number in numbers.items()
        if split_number(path.stem)[0] != number
    ]
    parked: list[tuple[Path, Path, str]] = []
    moves: Moves = []
    try:
        for index, (path, stem) in enumerate(changes):
            temporary = path.with_name(f"{_TEMPORARY_PREFIX}{index}{path.suffix}")
            path.rename(temporary)
            parked.append((path, temporary, stem))
        while parked:
            path, temporary, stem = parked[0]
            destination = unique_path(path.parent, stem, path.suffix)
            temporary.rename(destination)
            moves.append((path, destination))
            parked.pop(0)
    except OSError:
        for path, temporary, _ in parked:
            temporary.rename(unique_path(path.parent, path.stem, path.suffix))
        raise
    return moves
