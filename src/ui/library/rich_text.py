"""Conversion between poem lines and the document of a text edit."""

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QFont, QTextBlockFormat, QTextCharFormat, QTextCursor, QTextFormat
from PyQt6.QtWidgets import QTextEdit

from core.models import Line, PoemDocument, Run, TextStyle
from core.text.rich_edit import EditFinder

_LINE_SEPARATOR = "\u2028"
_SPLIT_ALLOWED = QTextFormat.Property.UserProperty + 1  # the stanza starting with the line may be torn between pages
_PAGE_BREAK = QTextFormat.PageBreakFlag.PageBreak_AlwaysBefore
_ALIGNMENTS = {
    "left": Qt.AlignmentFlag.AlignLeft,
    "center": Qt.AlignmentFlag.AlignHCenter,
    "right": Qt.AlignmentFlag.AlignRight,
    "justify": Qt.AlignmentFlag.AlignJustify,
}


def _char_format(style: TextStyle) -> QTextCharFormat:
    text_format = QTextCharFormat()
    if style.family:
        text_format.setFontFamilies([style.family])
    if style.size:
        text_format.setFontPointSize(style.size)
    if style.bold:
        text_format.setFontWeight(QFont.Weight.Bold)
    if style.italic:
        text_format.setFontItalic(True)
    if style.underline:
        text_format.setFontUnderline(True)
    if style.strike:
        text_format.setFontStrikeOut(True)
    if style.color:
        text_format.setForeground(QColor(style.color))
    if style.highlight:
        text_format.setBackground(QColor(style.highlight))
    return text_format


def _text_style(text_format: QTextCharFormat) -> TextStyle:
    has = text_format.hasProperty
    families = text_format.fontFamilies() if has(QTextFormat.Property.FontFamilies) else None
    return TextStyle(
        family=families[0] if families else "",
        size=text_format.fontPointSize() if has(QTextFormat.Property.FontPointSize) else 0.0,
        bold=has(QTextFormat.Property.FontWeight) and text_format.fontWeight() >= QFont.Weight.DemiBold,
        italic=text_format.fontItalic(),
        underline=text_format.fontUnderline(),
        strike=text_format.fontStrikeOut(),
        color=text_format.foreground().color().name() if has(QTextFormat.Property.ForegroundBrush) else "",
        highlight=text_format.background().color().name() if has(QTextFormat.Property.BackgroundBrush) else "",
    )


def starts_page(block_format: QTextBlockFormat) -> bool:
    """True when the line is the first of a page by the writer's will."""
    return bool(block_format.pageBreakPolicy() & _PAGE_BREAK)


def allows_split(block_format: QTextBlockFormat) -> bool:
    """True when the stanza that starts with the line may be torn between pages."""
    return block_format.boolProperty(_SPLIT_ALLOWED)


def with_flags(block_format: QTextBlockFormat, *, page_break: bool, split_allowed: bool) -> QTextBlockFormat:
    """Return a copy of the format that starts a page and/or lets its stanza split as told."""
    result = QTextBlockFormat(block_format)
    result.setPageBreakPolicy(_PAGE_BREAK if page_break else QTextFormat.PageBreakFlag.PageBreak_Auto)
    if split_allowed:
        result.setProperty(_SPLIT_ALLOWED, True)
    else:
        result.clearProperty(_SPLIT_ALLOWED)
    return result


def load_lines(edit: QTextEdit, poem: PoemDocument) -> None:
    """Show the lines of a poem with their formatting; the undo history starts empty."""
    font = QFont(poem.font_family)
    font.setPointSizeF(poem.font_size)
    font.setKerning(False)  # Word does not kern: with the same widths the lines wrap as in the file
    font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    edit.clear()
    edit.setFont(font)
    edit.document().setDefaultFont(font)
    cursor = QTextCursor(edit.document())
    cursor.beginEditBlock()  # one layout and one spelling pass for the whole text, not one per inserted piece
    for number, line in enumerate(poem.lines):
        block_format = QTextBlockFormat()
        if line.alignment:
            block_format.setAlignment(_ALIGNMENTS[line.alignment])
        if line.page_break or line.split_allowed:
            block_format = with_flags(block_format, page_break=line.page_break, split_allowed=line.split_allowed)
        if number:
            cursor.insertBlock(block_format, QTextCharFormat())
        else:
            cursor.setBlockFormat(block_format)
        for run in line.runs:
            cursor.insertText(run.text, _char_format(run.style))
    cursor.endEditBlock()
    edit.document().clearUndoRedoStacks()
    edit.moveCursor(QTextCursor.MoveOperation.Start)
    edit.setCurrentCharFormat(
        _char_format(poem.lines[0].runs[0].style) if poem.lines and poem.lines[0].runs else QTextCharFormat()
    )


def _alignment_name(block_format: QTextBlockFormat) -> str:
    if not block_format.hasProperty(QTextFormat.Property.BlockAlignment):
        return ""
    horizontal = block_format.alignment() & Qt.AlignmentFlag.AlignHorizontal_Mask
    return next((name for name, flag in _ALIGNMENTS.items() if horizontal == flag), "")


def read_lines(edit: QTextEdit) -> list[Line]:
    """Return the formatted lines of the edit."""
    lines = []
    block = edit.document().begin()
    while block.isValid():
        block_format = block.blockFormat()
        alignment = _alignment_name(block_format)
        page_break, split_allowed = starts_page(block_format), allows_split(block_format)
        runs: list[list[Run]] = [[]]
        iterator = block.begin()
        while not iterator.atEnd():
            fragment = iterator.fragment()
            style = _text_style(fragment.charFormat())
            for number, text in enumerate(fragment.text().split(_LINE_SEPARATOR)):
                if number:
                    runs.append([])
                if text:
                    runs[-1].append(Run(text, style))
            iterator += 1
        lines.append(Line(tuple(runs[0]), alignment, page_break, split_allowed))  # the flags are of the first line
        lines.extend(Line(tuple(line_runs), alignment) for line_runs in runs[1:])
        block = block.next()
    return [] if len(lines) == 1 and not lines[0].runs else lines


def replace_range(cursor: QTextCursor, start: int, end: int, replacement: str) -> None:
    """Replace the document range with text formatted like its first character."""
    cursor.setPosition(start + 1)
    text_format = cursor.charFormat()
    cursor.setPosition(start)
    cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
    cursor.insertText(replacement, text_format)


def replace_in_edit(edit: QTextEdit, find_edits: EditFinder, selection_only: bool = False) -> int:
    """Apply the finder to every line (or inside the selection) as one undo step; returns the count."""
    selection = edit.textCursor()
    limited = selection_only and selection.hasSelection()
    first, last = selection.selectionStart(), selection.selectionEnd()
    cursor = QTextCursor(edit.document())
    cursor.beginEditBlock()
    count = 0
    block = edit.document().lastBlock()
    while block.isValid():
        position = block.position()
        for start, end, replacement in reversed(find_edits(block.text())):
            if limited and not (first <= position + start and position + end <= last):
                continue
            replace_range(cursor, position + start, position + end, replacement)
            count += 1
        block = block.previous()
    cursor.endEditBlock()
    return count
