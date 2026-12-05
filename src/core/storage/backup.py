"""SQLite backup of the whole analysis result: books in order, poems and every copy."""
import os
import sqlite3
from collections import defaultdict
from contextlib import closing
from pathlib import Path

from core.models import PoemOccurrence
from core.text.poem_text import normalize_poem
from helpers.files import portable_path

_SCHEMA_VERSION = 2
_SCHEMA = f"""
PRAGMA user_version = {_SCHEMA_VERSION};
CREATE TABLE books (
    id INTEGER PRIMARY KEY,
    path TEXT NOT NULL UNIQUE
);
CREATE TABLE poems (
    id INTEGER PRIMARY KEY,
    normalized TEXT NOT NULL UNIQUE,
    language TEXT NOT NULL
);
CREATE TABLE occurrences (
    id INTEGER PRIMARY KEY,
    book_id INTEGER NOT NULL REFERENCES books(id),
    block_number INTEGER NOT NULL,
    poem_id INTEGER NOT NULL REFERENCES poems(id),
    heading TEXT NOT NULL,
    text TEXT NOT NULL,
    is_canonical INTEGER NOT NULL
);
CREATE VIEW book_poems AS
    SELECT b.path, o.block_number, o.heading, o.text, o.poem_id, o.is_canonical
    FROM occurrences o JOIN books b ON b.id = o.book_id
    ORDER BY o.id;
CREATE VIEW unique_poems AS
    SELECT o.poem_id AS id, b.path, o.block_number, o.heading, o.text, p.language
    FROM occurrences o JOIN books b ON b.id = o.book_id JOIN poems p ON p.id = o.poem_id
    WHERE o.is_canonical = 1
    ORDER BY o.id;
"""


def save_backup(path: Path, groups: list[list[PoemOccurrence]]) -> None:
    """Save the groups: books one after another, poems in book order (occurrences.id is the reading order)."""
    temp = path.with_name(path.name + ".tmp")
    temp.unlink(missing_ok=True)
    try:
        with closing(sqlite3.connect(temp)) as connection, connection:
            connection.executescript(_SCHEMA)
            copies = []
            for group in groups:
                poem_id = connection.execute(
                    "INSERT INTO poems (normalized, language) VALUES (?, ?)",
                    (normalize_poem(group[0].text), group[0].language),
                ).lastrowid
                copies.extend((item, poem_id, index == 0) for index, item in enumerate(group))

            copies.sort(key=lambda copy: (str(copy[0].path).casefold(), copy[0].block_number))
            book_ids: dict[Path, int] = {}
            for item, poem_id, is_canonical in copies:
                if item.path not in book_ids:
                    book_ids[item.path] = connection.execute(
                        "INSERT INTO books (path) VALUES (?)", (str(item.path),)
                    ).lastrowid
                connection.execute(
                    "INSERT INTO occurrences (book_id, block_number, poem_id, heading, text, "
                    "is_canonical) VALUES (?, ?, ?, ?, ?, ?)",
                    (book_ids[item.path], item.block_number, poem_id,
                     item.heading, item.text, is_canonical),
                )
        os.replace(temp, path)
    except Exception:
        temp.unlink(missing_ok=True)
        raise


def load_backup(path: Path) -> list[list[PoemOccurrence]]:
    """Load groups from a backup; the first copy of every group is the one that gets exported."""
    with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as connection:
        if connection.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("Файл резервной копии повреждён.")
        if connection.execute("PRAGMA user_version").fetchone()[0] != _SCHEMA_VERSION:
            raise ValueError("Резервная копия создана другой версией программы.")
        rows = connection.execute(
            "SELECT o.poem_id, b.path, o.block_number, o.heading, o.text, p.language, o.is_canonical "
            "FROM occurrences o JOIN books b ON b.id = o.book_id JOIN poems p ON p.id = o.poem_id "
            "ORDER BY o.id"
        ).fetchall()

    grouped: dict[int, list[tuple[bool, PoemOccurrence]]] = defaultdict(list)
    for poem_id, source, block_number, heading, text, language, is_canonical in rows:
        grouped[poem_id].append(
            (not is_canonical, PoemOccurrence(Path(portable_path(source)), heading, text, block_number, language))
        )
    return [[item for _, item in sorted(copies, key=lambda copy: copy[0])] for copies in grouped.values()]
