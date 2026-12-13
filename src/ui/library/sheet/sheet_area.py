"""The desk of poem sheets: flow of pages and the status bar; the text keeps its font size at any zoom."""

from PyQt6.QtCore import QObject, QRectF, pyqtSignal
from PyQt6.QtWidgets import QGraphicsItem, QLabel, QWidget

from components.badge_button import BadgeButton
from components.icon_button import IconButton
from components.zoom_desk import DEFAULT_ZOOM, ZoomDesk
from core.state.ui_state import ui_state
from core.text.poem_text import PROOFING
from ui.library.sheet.poem_sheet import PoemSheet, page_pixels
from ui.library.sheet.sheet_paper import PAGE_GAP

_CURSOR_MARGIN = 40
_DIMMED_OPACITY = 0.45
_FLOW_KEY = "pages_in_rows"
_ROWS_BUTTON = ("fill/pages-row-fill.svg", "Листы в ряд по ширине. Нажмите, чтобы друг под другом (Ctrl 8)")
_COLUMN_BUTTON = ("fill/pages-column-fill.svg", "Листы друг под другом. Нажмите, чтобы в ряд по ширине (Ctrl 8)")


class _SheetFlow(QObject):
    """How every desk lays out its pages: one under another, or in rows as many as the width holds."""

    changed = pyqtSignal()

    @property
    def in_rows(self) -> bool:
        """True while the pages stand in rows."""
        return ui_state.get(_FLOW_KEY, False)

    def toggle(self) -> None:
        """Switch every desk to the other flow."""
        ui_state.set(_FLOW_KEY, not self.in_rows)
        self.changed.emit()


_flow = _SheetFlow()


class SheetArea(ZoomDesk):
    """Shows sheets one under another, or in rows as many as fit, with a status bar next to the zoom panel."""

    def __init__(self, zoom_key: str, parent=None):
        super().__init__(zoom_key, parent=parent)
        self._sheets: dict[PoemSheet, object] = {}
        self._columns = 1
        self.state_label = QLabel()
        self.state_label.setObjectName("mutedLabel")
        self.state_label.setWordWrap(True)
        self.selection_label = QLabel()
        self.selection_label.setObjectName("mutedLabel")
        self.statistics_label = QLabel()
        self.statistics_label.setObjectName("mutedLabel")
        self.statistics_label.hide()
        self.language_label = QLabel()
        self.language_label.setObjectName("mutedLabel")
        self.error_badge = BadgeButton(
            "line/error-warning-line.svg", "Ошибок: {count}. Проверить орфографию (F7)", "errorBadge", "spelling_error"
        )
        self._flow_button = IconButton(*_COLUMN_BUTTON)

        status_widgets = (
            self.state_label,
            self.selection_label,
            self.statistics_label,
            self.language_label,
            self.error_badge,
            self._flow_button,
        )
        for position, widget in enumerate(status_widgets):
            self.zoom_layout.insertWidget(position, widget)
        self.zoom_layout.setStretchFactor(self.state_label, 1)

        self._flow_button.clicked.connect(self.toggle_flow)
        _flow.changed.connect(self._on_flow_changed)
        self.start_zoom(ui_state.get(zoom_key, DEFAULT_ZOOM))
        self._update_flow_button()

    def page_width(self) -> float:
        """The width of a page of a sheet."""
        return page_pixels()[0]

    def placed_items(self) -> list[tuple[QGraphicsItem, float, float]]:
        """The sheets from top to bottom with their sizes."""
        return [(proxy, sheet.width(), sheet.height()) for sheet, proxy in self._sheets.items()]

    def row_room(self) -> float:
        """One page in a column, all the view shows in rows."""
        return super().row_room() if _flow.in_rows else self.page_width()

    def set_room(self, room: float) -> None:
        """Give the sheets as many columns of pages as a row holds."""
        self._columns = int((room + PAGE_GAP) // (self.page_width() + PAGE_GAP))
        for sheet in self._sheets:
            sheet.set_columns(self._columns)

    def set_dimmed(self, sheet: PoemSheet, dimmed: bool) -> None:
        """Fade a sheet that has nothing to look at; it stays usable."""
        self._sheets[sheet].setOpacity(_DIMMED_OPACITY if dimmed else 1.0)

    def toggle_flow(self) -> None:
        """Switch every desk between pages one under another and pages in rows."""
        _flow.toggle()

    @property
    def sheets(self) -> list[PoemSheet]:
        """The sheets from top to bottom."""
        return list(self._sheets)

    def add_status_widget(self, widget: QWidget) -> None:
        """Put a widget in the status bar, after the error badge."""
        self.zoom_layout.insertWidget(self.zoom_layout.indexOf(self.error_badge) + 1, widget)

    def show_language(self, language: str) -> None:
        """Show the proofing language of the text with what it means as the tooltip; nothing for an empty sheet."""
        code, hint = PROOFING.get(language, ("", ""))
        self.language_label.setText(f"Язык: {code}" if code else "")
        self.language_label.setToolTip(hint)

    def show_selection(self, lines: int, filled: int) -> None:
        """Say how many lines are selected (the tooltip: how many of them have text); nothing when none."""
        self.selection_label.setText(f"Выделено строк: {lines}" if lines else "")
        self.selection_label.setToolTip(f"Непустых: {filled}" if lines else "")

    def show_statistics(self, summary: str, details: str) -> None:
        """Show live word and character counts, with the full structure in the tooltip."""
        self.statistics_label.setText(summary)
        self.statistics_label.setToolTip(details)
        self.statistics_label.setVisible(bool(summary))

    def add_sheet(self, sheet: PoemSheet) -> None:
        """Put a sheet after the others."""
        self._sheets[sheet] = self.scene.addWidget(sheet)
        sheet.set_columns(self._columns)
        sheet.resized.connect(self.arrange)
        sheet.body_edit.cursorPositionChanged.connect(self._follow_cursor)
        self.arrange()

    def remove_sheet(self, sheet: PoemSheet) -> None:
        """Take a sheet off the desk and destroy it."""
        proxy = self._sheets.pop(sheet)
        sheet.clear()
        self.scene.removeItem(proxy)
        proxy.deleteLater()
        self.arrange()

    def show_sheet(self, sheet: PoemSheet) -> None:
        """Scroll to the top of a sheet."""
        position = self._sheets[sheet].pos()
        height = self.view.viewport().height() / self.view.transform().m22()
        self.view.ensureVisible(QRectF(position.x() + page_pixels()[0] / 2, position.y(), 1, height), 0, 0)
        self.center_horizontally()

    def focus_line(self, sheet: PoemSheet, number: int) -> None:
        """Put the keyboard into a sheet and select a line of it."""
        self.view.setFocus()
        self.scene.setFocusItem(self._sheets[sheet])
        sheet.go_to_line(number)
        self.reveal_cursor(sheet)

    def reveal_cursor(self, sheet: PoemSheet) -> None:
        """Scroll so that the current place of a sheet is visible."""
        scene_rectangle = self._sheets[sheet].mapRectToScene(QRectF(sheet.current_rectangle()))
        self.view.ensureVisible(scene_rectangle, _CURSOR_MARGIN, _CURSOR_MARGIN)

    def _follow_cursor(self) -> None:
        for sheet in self._sheets:
            if sheet.body_edit is self.sender() and sheet.body_edit.hasFocus():
                self.reveal_cursor(sheet)

    def _on_flow_changed(self) -> None:
        self._update_flow_button()
        self.fit_row()
        self.center_horizontally()

    def _update_flow_button(self) -> None:
        """Show the flow the desks have now."""
        self._flow_button.set_icon_name(*(_ROWS_BUTTON if _flow.in_rows else _COLUMN_BUTTON))
