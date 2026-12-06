"""Draws the marks of the library tree: the open file, its misspelled words, the duplicate counter and the poems of a folder."""
from PyQt6.QtCore import QRect, Qt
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
        load_icon(icon_name, QColor(color)).paint(
            painter, badge.left() + _BADGE_MARGIN, badge.center().y() - _ICON_SIZE // 2, _ICON_SIZE, _ICON_SIZE
        )
        painter.drawText(badge.adjusted(_ICON_SIZE, 0, 0, 0), Qt.AlignmentFlag.AlignCenter, str(count))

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
            self._draw_badge(painter, badge, "line/file-copy-line.svg", tokens["duplicate"], len(copies))
            right = badge.left() - _BADGE_MARGIN
        if errors := model.errors_of(path):
            badge = self.error_badge_rect(option.rect, bool(copies))
            self._draw_badge(painter, badge, "line/error-warning-line.svg", tokens["spelling_error"], errors)
            right = badge.left() - _BADGE_MARGIN
        if is_open:
            painter.fillRect(option.rect.left(), option.rect.top(), _MARK_WIDTH, option.rect.height(), QColor(tokens["accent"]))
            load_icon("line/eye-line.svg", QColor(tokens["accent"])).paint(
                painter, right - _ICON_SIZE - _BADGE_MARGIN, option.rect.center().y() - _ICON_SIZE // 2,
                _ICON_SIZE, _ICON_SIZE,
            )
        if count := model.poem_count_of(index):
            is_selected = option.state & QStyle.StateFlag.State_Selected
            painter.setPen(option.palette.highlightedText().color() if is_selected else QColor(tokens["text_muted"]))
            painter.drawText(
                option.rect.adjusted(0, 0, -_BADGE_MARGIN, 0),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, str(count),
            )
        painter.restore()
