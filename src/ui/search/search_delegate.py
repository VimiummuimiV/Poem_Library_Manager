"""Draws the rich-text rows of the search results."""

from PyQt6.QtCore import QSize, Qt
from PyQt6.QtGui import QAbstractTextDocumentLayout, QFont, QPalette, QTextDocument, QTextOption
from PyQt6.QtWidgets import QStyle, QStyledItemDelegate, QStyleOptionViewItem

HTML_ROLE = Qt.ItemDataRole.UserRole + 1
_ROW_PADDING = 8


def _document(html: str, font: QFont) -> QTextDocument:
    document = QTextDocument()
    document.setDefaultFont(font)
    document.setDefaultTextOption(QTextOption(Qt.AlignmentFlag.AlignLeft))
    document.setHtml(html)
    return document


class HtmlDelegate(QStyledItemDelegate):
    """Shows the HTML stored in HTML_ROLE instead of the item text."""

    def paint(self, painter, option, index):
        """Draw the item background, then the rich text."""
        options = QStyleOptionViewItem(option)
        self.initStyleOption(options, index)
        options.text = ""
        options.widget.style().drawControl(QStyle.ControlElement.CE_ItemViewItem, options, painter, options.widget)

        document = _document(index.data(HTML_ROLE) or "", options.font)
        context = QAbstractTextDocumentLayout.PaintContext()
        selected = bool(options.state & QStyle.StateFlag.State_Selected)
        color_role = QPalette.ColorRole.HighlightedText if selected else QPalette.ColorRole.Text
        context.palette.setColor(QPalette.ColorRole.Text, options.palette.color(color_role))
        painter.save()
        painter.setClipRect(options.rect)
        painter.translate(
            options.rect.left(), options.rect.top() + (options.rect.height() - document.size().height()) / 2
        )
        document.documentLayout().draw(painter, context)
        painter.restore()

    def sizeHint(self, option, index):
        """The size of the rendered text."""
        document = _document(index.data(HTML_ROLE) or "", option.font)
        return QSize(int(document.idealWidth()) + _ROW_PADDING, int(document.size().height()) + _ROW_PADDING)
