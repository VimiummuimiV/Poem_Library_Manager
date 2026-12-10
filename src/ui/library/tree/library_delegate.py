"""Draws the marks of the library tree: the open file, its misspelled words, the duplicate counter and the poems of afolder."""

from PyQt6.QtCore import QPointF, QRect, QSize, Qt
from PyQt6.QtGui import QColor, QFont, QPainter
from PyQt6.QtWidgets import QStyle, QStyledItemDelegate, QStyleOptionViewItem

from components.icon_button import load_icon
from themes.theme import theme_manager

_BADGE_WIDTH = 42
_BADGE_MARGIN = 4
_ICON_SIZE = 14
_MARK_WIDTH = 4
_MARK_SPACE = 24
_RADIUS = 6


class LibraryDelegate(QStyledItemDelegate):
    """The open file gets an accent bar and an eye; duplicates get a badge with their number of copies; a folder shows its poems."""

    def badge_rect(self, row: QRect) -> QRect:
        """Return where the duplicate badge of a row is."""
        return QRect(row.right() - _BADGE_WIDTH - _BADGE_MARGIN, row.top() + 2, _BADGE_WIDTH, row.height() - 4)

    def error_badge_rect(self, row: QRect, has_copies: bool) -> QRect:
        """Return where the badge of the misspelled words of a row is: left of the duplicate badge."""
        right = self.badge_rect(row).left() - _BADGE_MARGIN if has_copies else row.right() - _BADGE_MARGIN
        return QRect(right - _BADGE_WIDTH, row.top() + 2, _BADGE_WIDTH, row.height() - 4)

    def initStyleOption(self, option, index):
        """Bold the open file and keep the name clear of the marks."""
        super().initStyleOption(option, index)
        model = index.model()
        path = model.path_of(index)
        reserved = _BADGE_WIDTH + 2 * _BADGE_MARGIN if model.copies_of(path) else 0
        if model.errors_of(path):
            reserved += _BADGE_WIDTH + _BADGE_MARGIN
        if count := model.poem_count_of(index):
            reserved += option.fontMetrics.horizontalAdvance(str(count)) + _BADGE_MARGIN
        if path == model.open_path:
            reserved += _MARK_SPACE
            option.font.setWeight(QFont.Weight.Bold)
            option.fontMetrics = type(option.fontMetrics)(option.font)
        if reserved:
            available = option.rect.width() - reserved - option.decorationSize.width() - 3 * _BADGE_MARGIN
            option.text = option.fontMetrics.elidedText(option.text, Qt.TextElideMode.ElideRight, max(available, 0))

    def _draw_badge(self, painter: QPainter, badge: QRect, icon_name: str, color: str, count: int) -> None:
        painter.setPen(QColor(color))
        painter.setBrush(QColor(theme_manager.tokens["card_bg"]))
        painter.drawRoundedRect(badge, _RADIUS, _RADIUS)
        self._draw_icon(painter, icon_name, color, badge.left() + _BADGE_MARGIN, badge)
        # digits are centered by their own height: centering the line of the font leaves them off the icon
        text, metrics = str(count), painter.fontMetrics()
        left = badge.left() + _ICON_SIZE + (badge.width() - _ICON_SIZE - metrics.horizontalAdvance(text)) / 2
        painter.drawText(QPointF(left, badge.top() + (badge.height() + metrics.capHeight()) / 2), text)

    def _draw_icon(self, painter: QPainter, icon_name: str, color: str, left: int, row: QRect) -> None:
        """Draw an icon in the middle of the height of a row or a badge."""
        top = row.top() + (row.height() - _ICON_SIZE) // 2
        pixmap = load_icon(icon_name, QColor(color)).pixmap(QSize(_ICON_SIZE, _ICON_SIZE))
        painter.drawPixmap(left, top, pixmap)

    def paint(self, painter, option, index):
        """Draw the tint of a duplicate of the open file and the marks; the open file has no fill, it would look selected."""
        model = index.model()
        path = model.path_of(index)
        tokens = theme_manager.tokens
        is_open = path == model.open_path
        copies = model.copies_of(path)
        if model.open_path in copies:
            painter.fillRect(option.rect, QColor(tokens["duplicate_soft"]))
        super().paint(painter, QStyleOptionViewItem(option), index)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        right = option.rect.right() - _BADGE_MARGIN
        if copies:
            badge = self.badge_rect(option.rect)
            self._draw_badge(painter, badge, "fill/file-copy-fill.svg", tokens["duplicate"], len(copies))
            right = badge.left() - _BADGE_MARGIN
        if errors := model.errors_of(path):
            badge = self.error_badge_rect(option.rect, bool(copies))
            self._draw_badge(painter, badge, "line/error-warning-line.svg", tokens["spelling_error"], errors)
            right = badge.left() - _BADGE_MARGIN
        if is_open:
            painter.fillRect(
                option.rect.left(), option.rect.top(), _MARK_WIDTH, option.rect.height(), QColor(tokens["accent"])
            )
            left = right - _ICON_SIZE - _BADGE_MARGIN
            self._draw_icon(painter, "fill/eye-fill.svg", tokens["accent"], left, option.rect)
        if count := model.poem_count_of(index):
            is_selected = option.state & QStyle.StateFlag.State_Selected
            painter.setPen(option.palette.highlightedText().color() if is_selected else QColor(tokens["text_muted"]))
            painter.drawText(
                option.rect.adjusted(0, 0, -_BADGE_MARGIN, 0),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                str(count),
            )
        painter.restore()
