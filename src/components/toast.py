"""A small animated status message attached to the main window."""

from enum import Enum

from PyQt6.QtCore import QEasingCurve, QEvent, QRect, Qt, QTimer, QVariantAnimation
from PyQt6.QtGui import QColor, QCursor
from PyQt6.QtWidgets import QApplication, QFrame, QGraphicsOpacityEffect, QHBoxLayout, QLabel, QWidget

from components.icon_button import load_icon
from themes.theme import theme_manager

_MINIMUM_DURATION_MS = 2200
_MAXIMUM_DURATION_MS = 7000
_MS_PER_CHARACTER = 60
_ENTER_MS = 220
_EXIT_MS = 300
_SLIDE_DISTANCE = 18
_TOP_MARGIN = 14
_DODGE_PADDING = 12
_DODGE_MS = 180
_CURSOR_POLL_MS = 50
_ICON_SIZE = 18
_MIN_WIDTH = 240
_MAX_WIDTH = 560
_MAX_TEXT_WIDTH = 500
_PADDING_HORIZONTAL = 16
_PADDING_VERTICAL = 10
_SPACING = 10
_BREAK_OPPORTUNITY = "\u200b"  # zero width space: lets a long Windows path wrap after a backslash


class ToastKind(Enum):
    """The color and icon used for a toast message."""

    SUCCESS = ("fill/check-fill.svg", "success")
    ERROR = ("line/error-warning-line.svg", "spelling_error")
    WARNING = ("line/error-warning-line.svg", "duplicate")
    INFO = ("fill/information-fill.svg", "accent")
    UPDATE = ("line/refresh-line.svg", "accent")


class Toast(QFrame):
    """One reusable toast of a window; a new message replaces the one on screen."""

    def __init__(self, host: QWidget):
        super().__init__(host)
        self._host = host
        self._kind: ToastKind | None = None
        self._progress = 0.0
        self._dodge = 0.0
        self._is_dodged = False
        self._curve = QEasingCurve(QEasingCurve.Type.OutCubic)

        self.setObjectName("toast")
        self.setMinimumWidth(_MIN_WIDTH)
        self.setMaximumWidth(_MAX_WIDTH)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

        self._icon_label = QLabel()
        self._text_label = QLabel()
        self._text_label.setWordWrap(True)
        self._text_label.setMaximumWidth(_MAX_TEXT_WIDTH)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(_PADDING_HORIZONTAL, _PADDING_VERTICAL, _PADDING_HORIZONTAL, _PADDING_VERTICAL)
        layout.setSpacing(_SPACING)
        layout.addWidget(self._icon_label)
        layout.addWidget(self._text_label, 1)

        self._opacity_effect = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self._opacity_effect)

        self._animation = QVariantAnimation(self)
        self._animation.valueChanged.connect(self._apply_progress)
        self._animation.finished.connect(self._finish)

        self._dodge_animation = QVariantAnimation(self)
        self._dodge_animation.setDuration(_DODGE_MS)
        self._dodge_animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._dodge_animation.valueChanged.connect(self._apply_dodge)

        self._cursor_timer = QTimer(self)
        self._cursor_timer.setInterval(_CURSOR_POLL_MS)
        self._cursor_timer.timeout.connect(self._follow_cursor)

        host.installEventFilter(self)
        theme_manager.theme_changed.connect(self._refresh_theme)
        self.hide()

    def show_message(
        self,
        text: str,
        kind: ToastKind = ToastKind.INFO,
        duration_ms: int | None = None,
    ) -> None:
        """Show a colored message, then fade it out; a longer message stays longer unless duration_ms is given."""
        if duration_ms is None:
            duration_ms = min(_MAXIMUM_DURATION_MS, max(_MINIMUM_DURATION_MS, len(text) * _MS_PER_CHARACTER))
        is_update = self.isVisible() and kind is self._kind
        if not is_update:
            self._apply_kind(kind)
            self._dodge_animation.stop()
            self._dodge = 0.0
            self._is_dodged = False
        self._text_label.setText(text.replace("\\", "\\" + _BREAK_OPPORTUNITY))
        # a wrapping label picks a narrow width by itself, so the width of the text is asked for
        lines_width = self._text_label.fontMetrics().horizontalAdvance(text)
        self._text_label.setMinimumWidth(min(lines_width + 1, _MAX_TEXT_WIDTH, self._host.width() // 2))
        self.adjustSize()
        self._animation.stop()
        self._start_animation(duration_ms, self._progress if is_update else 0.0)
        self.show()
        self.raise_()
        self._animation.start()
        self._cursor_timer.start()

    def eventFilter(self, watched, event) -> bool:
        """Stay at the top center while the window is resized."""
        if watched is self._host and event.type() == QEvent.Type.Resize and self.isVisible():
            self._place()
        return super().eventFilter(watched, event)

    def _apply_kind(self, kind: ToastKind) -> None:
        self._kind = kind
        self.setProperty("kind", kind.name.lower())
        self.style().unpolish(self)
        self.style().polish(self)
        icon_name, color_token = kind.value
        icon = load_icon(icon_name, color=QColor(theme_manager.tokens[color_token]))
        self._icon_label.setPixmap(icon.pixmap(_ICON_SIZE, _ICON_SIZE))

    def _refresh_theme(self) -> None:
        if self._kind is not None:
            self._apply_kind(self._kind)

    def _start_animation(self, duration_ms: int, start_progress: float) -> None:
        """Rise from start_progress to fully visible, hold, then fade away."""
        enter_ms = round(_ENTER_MS * (1.0 - start_progress))
        total_ms = enter_ms + duration_ms + _EXIT_MS
        key_values = [(0.0, start_progress)]
        if enter_ms:
            key_values.append((enter_ms / total_ms, 1.0))
        key_values += [(1.0 - _EXIT_MS / total_ms, 1.0), (1.0, 0.0)]
        self._animation.setDuration(total_ms)
        self._animation.setKeyValues(key_values)
        self._apply_progress(start_progress)

    def _finish(self) -> None:
        self._cursor_timer.stop()
        self.hide()

    def _follow_cursor(self) -> None:
        """Move down while the cursor is near the toast's normal position."""
        home = QRect((self._host.width() - self.width()) // 2, _TOP_MARGIN, self.width(), self.height())
        is_near = home.adjusted(-_DODGE_PADDING, -_DODGE_PADDING, _DODGE_PADDING, _DODGE_PADDING).contains(
            self._host.mapFromGlobal(QCursor.pos())
        )
        if is_near == self._is_dodged:
            return
        self._is_dodged = is_near
        self._dodge_animation.stop()
        self._dodge_animation.setStartValue(self._dodge)
        self._dodge_animation.setEndValue(1.0 if is_near else 0.0)
        self._dodge_animation.start()

    def _apply_dodge(self, dodge: float) -> None:
        self._dodge = dodge
        self._place()

    def _apply_progress(self, progress: float) -> None:
        self._progress = progress
        self._opacity_effect.setOpacity(progress)
        self._place()

    def _place(self) -> None:
        slide = round((1.0 - self._curve.valueForProgress(self._progress)) * _SLIDE_DISTANCE)
        dodge_distance = round(self._dodge * (self.height() + _TOP_MARGIN))
        self.move((self._host.width() - self.width()) // 2, _TOP_MARGIN + dodge_distance - slide)


def show_toast(
    widget: QWidget,
    text: str,
    kind: ToastKind = ToastKind.INFO,
    duration_ms: int | None = None,
) -> None:
    """Show a toast on the window that owns the widget, when it has one."""
    toast = widget.window().findChild(Toast, options=Qt.FindChildOption.FindDirectChildrenOnly)
    if toast is not None:
        toast.show_message(text, kind, duration_ms)


def copy_text_with_toast(widget: QWidget, text: str, message: str = "Скопировано") -> None:
    """Copy text to the clipboard and confirm it with a success toast."""
    if not text.strip():
        show_toast(widget, "Нечего копировать", ToastKind.WARNING)
        return
    QApplication.clipboard().setText(text)
    show_toast(widget, message, ToastKind.SUCCESS)
