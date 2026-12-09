"""Rounded backgrounds of selections, found words and misspelled words: Qt paints them with square corners."""

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import QTextEdit

MARK_RADIUS = 3.0


def paint_rounded(painter: QPainter, rects: list[QRectF], color: QColor) -> None:
    """Fill the rectangles with the color and softly rounded corners."""
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(color)
    for rect in rects:
        painter.drawRoundedRect(rect, MARK_RADIUS, MARK_RADIUS)


def text_span_rects(edit: QTextEdit, start: int, end: int) -> list[QRectF]:
    """One rectangle per line for the characters start to end of a text edit, in coordinates of its viewport."""
    offset = QPointF(edit.horizontalScrollBar().value(), edit.verticalScrollBar().value())
    newline_width = edit.fontMetrics().horizontalAdvance(" ")  # a selected line break is shown as a space
    rects = []
    block = edit.document().findBlock(start)
    while block.isValid() and block.position() < end:
        layout = block.layout()
        first = max(start - block.position(), 0)
        last = min(end - block.position(), block.length() - 1)
        continues = end > block.position() + block.length() - 1
        for number in range(layout.lineCount()):
            line = layout.lineAt(number)
            line_end = line.textStart() + line.textLength()
            has_newline = continues and number == layout.lineCount() - 1
            left_end, right_end = max(first, line.textStart()), min(last, line_end)
            if left_end >= right_end and not has_newline:
                continue
            left = line.cursorToX(left_end)[0]
            right = line.cursorToX(max(left_end, right_end))[0] + (newline_width if has_newline else 0)
            rects.append(
                QRectF(layout.position().x() + left, layout.position().y() + line.y(), right - left, line.height())
                .translated(-offset)
            )
        block = block.next()
    return rects
