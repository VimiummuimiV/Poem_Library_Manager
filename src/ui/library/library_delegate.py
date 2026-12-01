"""Draws the marks of the library tree: the open file and the duplicate counter."""
from PyQt6.QtCore import QRect, Qt
from PyQt6.QtGui import QColor, QFont, QPainter
from PyQt6.QtWidgets import QStyledItemDelegate, QStyleOptionViewItem

from components.icon_button import load_icon
from themes.theme import theme_manager

_BADGE_WIDTH = 42
_BADGE_MARGIN = 4
_ICON_SIZE = 14
_MARK_WIDTH = 4
_MARK_SPACE = 24
_RADIUS = 6


class LibraryDelegate(QStyledItemDelegate):
    """The open file gets an accent bar and an eye; duplicates get a badge with their number of copies."""

    def badge_rect(self, row: QRect) -> QRect:
        """Return where the duplicate badge of a row is."""
        return QRect(row.right() - _BADGE_WIDTH - _BADGE_MARGIN, row.top() + 2, _BADGE_WIDTH, row.height() - 4)

    def initStyleOption(self, option, index):
        """Bold the open file and keep the name clear of the marks."""
        super().initStyleOption(option, index)
        model = index.model()
        path = model.path_of(index)
        reserved = _BADGE_WIDTH + 2 * _BADGE_MARGIN if model.copies_of(path) else 0
        if path == model.open_path:
            reserved += _MARK_SPACE
            option.font.setWeight(QFont.Weight.Bold)
            option.fontMetrics = type(option.fontMetrics)(option.font)
        if reserved:
            available = option.rect.width() - reserved - option.decorationSize.width() - 3 * _BADGE_MARGIN
            option.text = option.fontMetrics.elidedText(option.text, Qt.TextElideMode.ElideRight, max(available, 0))

    def paint(self, painter, option, index):
        """Draw the tint under the row and the marks over it."""
        model = index.model()
        path = model.path_of(index)
        tokens = theme_manager.tokens
        is_open = path == model.open_path
        copies = model.copies_of(path)
        if is_open:
            painter.fillRect(option.rect, QColor(tokens["accent_soft"]))
        elif model.open_path in copies:
            painter.fillRect(option.rect, QColor(tokens["duplicate_soft"]))
        super().paint(painter, QStyleOptionViewItem(option), index)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        right = option.rect.right() - _BADGE_MARGIN
        if copies:
            badge = self.badge_rect(option.rect)
            painter.setPen(QColor(tokens["duplicate"]))
            painter.setBrush(QColor(tokens["card_bg"]))
            painter.drawRoundedRect(badge, _RADIUS, _RADIUS)
            icon_top = badge.center().y() - _ICON_SIZE // 2
            load_icon("line/file-copy-line.svg", QColor(tokens["duplicate"])).paint(
                painter, badge.left() + _BADGE_MARGIN, icon_top, _ICON_SIZE, _ICON_SIZE
            )
            painter.drawText(badge.adjusted(_ICON_SIZE, 0, 0, 0), Qt.AlignmentFlag.AlignCenter, str(len(copies)))
            right = badge.left() - _BADGE_MARGIN
        if is_open:
            painter.fillRect(option.rect.left(), option.rect.top(), _MARK_WIDTH, option.rect.height(), QColor(tokens["accent"]))
            load_icon("line/eye-line.svg", QColor(tokens["accent"])).paint(
                painter, right - _ICON_SIZE - _BADGE_MARGIN, option.rect.center().y() - _ICON_SIZE // 2,
                _ICON_SIZE, _ICON_SIZE,
            )
        painter.restore()
