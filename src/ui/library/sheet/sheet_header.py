"""The strip above a sheet: the file, its script, how alike it is, and actions on it."""

from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from components.badge_button import BadgeButton
from components.elided_label import ElidedLabel


class SheetHeader(QFrame):
    """Shown over a compared sheet; styled like the rest of the window, not like paper."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("sheetHeader")
        self._name_label = ElidedLabel()
        self._name_label.setObjectName("sheetFileName")
        self._script_label = QLabel()
        self._script_label.setObjectName("mutedLabel")
        self._match_label = QLabel()
        self._match_label.setObjectName("matchBadge")
        self.error_badge = BadgeButton(
            "line/error-warning-line.svg", "Ошибок: {count}. Проверить орфографию", "errorBadge", "spelling_error"
        )

        text_layout = QVBoxLayout()
        text_layout.setSpacing(2)
        text_layout.addWidget(self._name_label)
        text_layout.addWidget(self._script_label)
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(16, 8, 8, 8)
        self._layout.setSpacing(8)
        self._layout.addLayout(text_layout, 1)
        self._layout.addWidget(self.error_badge, 0, Qt.AlignmentFlag.AlignVCenter)
        self._layout.addWidget(self._match_label, 0, Qt.AlignmentFlag.AlignVCenter)

    def add_actions(self, *widgets: QWidget) -> None:
        """Put buttons at the right end."""
        for widget in widgets:
            self._layout.addWidget(widget)

    def describe(self, path: Path, script: str, match_text: str, is_exact: bool) -> None:
        """Show the facts about the file of the sheet."""
        self._name_label.set_full_text(f"{path.parent.name} / {path.stem}")
        self._name_label.setToolTip(str(path))
        self._script_label.setText(script)
        self._match_label.setText(match_text)
        self._match_label.setProperty("exact", is_exact)
        # a changed property needs the style applied again
        self._match_label.style().unpolish(self._match_label)
        self._match_label.style().polish(self._match_label)
