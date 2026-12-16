"""Small helpers for the text cursor of Qt."""

from PyQt6.QtGui import QTextCursor


def select_span(cursor: QTextCursor, start: int, end: int) -> QTextCursor:
    """Select the characters from start to end with the cursor, and return the cursor."""
    cursor.setPosition(start)
    cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
    return cursor
