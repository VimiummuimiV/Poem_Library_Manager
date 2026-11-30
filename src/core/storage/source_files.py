"""Editing the source TXT files."""
import os
import shutil

from core.models import PoemOccurrence
from core.text.poem_text import normalize_poem, read_txt, split_poems


def remove_poem(occurrence: PoemOccurrence) -> None:
    """Delete one poem block from its source TXT file; the first original is kept as *.bak."""
    text, encoding = read_txt(occurrence.path)
    poems = split_poems(text)
    index = occurrence.block_number - 1
    if index >= len(poems) or normalize_poem(poems[index][1]) != normalize_poem(occurrence.text):
        raise ValueError("Файл изменился после сканирования. Выполни поиск заново.")

    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    start, end = poems[index][2], poems[index][3] + 1
    while end < len(lines) and not lines[end].strip():
        end += 1
    if end == len(lines):
        while start > 0 and not lines[start - 1].strip():
            start -= 1

    kept = lines[:start] + lines[end:]
    while kept and not kept[-1].strip():
        kept.pop()
    eol = "\r\n" if "\r\n" in text else "\n"
    data = (eol.join(kept) + eol if kept else "").encode(encoding)

    backup = occurrence.path.with_name(occurrence.path.name + ".bak")
    if not backup.exists():
        shutil.copy2(occurrence.path, backup)
    temp = occurrence.path.with_name(occurrence.path.name + ".tmp")
    temp.write_bytes(data)
    os.replace(temp, occurrence.path)
