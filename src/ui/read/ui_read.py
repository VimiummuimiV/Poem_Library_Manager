"""Reading mode: one poem at a time in a narrow column over the whole window, read-only."""
from dataclasses import replace
from pathlib import Path

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QFont, QKeySequence, QShortcut
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QTextEdit, QVBoxLayout

from components.icon_button import IconButton
from components.scroll_edge_button import ScrollEdgeButton
from components.zoom_shortcuts import add_zoom_shortcuts
from core.models import Line, PoemDocument, Run
from core.state.ui_state import ui_state
from core.storage.poem_files import is_text_file, read_poem
from themes.theme import theme_manager
from ui.library.rich_text import load_lines

_STATE_KEY = "read_mode"
_DEFAULT_ZOOM = 120  # reading is done at a larger size than editing
_ZOOM_STEP = 10
_ZOOM_RANGE = (60, 300)
_COLUMN_WIDTH = 620  # pixels at 100 %
_COLUMN_PADDING = 40
_TITLE_SCALE = 1.5
_PAPER_LOOK = ("line/file-list-3-line.svg", "Вид: лист на столе")
_PLAIN_LOOK = ("line/text-line.svg", "Вид: просто текст")
_SCROLL_BAR_ALLOWANCE = 8
_SCROLL_LINES = 3
_UNREADABLE = "Не удалось прочитать файл"


def _scaled(poem: PoemDocument, factor: float) -> PoemDocument:
    """A copy of the poem with every font size multiplied; a size of 0 means the default and stays."""
    lines = [
        Line(tuple(Run(run.text, replace(run.style, size=run.style.size * factor)) for run in line.runs), line.alignment)
        for line in poem.lines
    ]
    return replace(poem, lines=lines, font_size=poem.font_size * factor)


class _ReadText(QTextEdit):
    """A read-only text whose Ctrl + wheel is the zoom of the reading mode, not of the text edit."""

    zoom_requested = pyqtSignal(int)

    def center_content(self) -> None:
        """Put the poem in the middle: the free width beside its longest line becomes the margins of the view."""
        document = self.document()
        document.setTextWidth(-1)
        free = self.width() - document.idealWidth() - 2 * document.documentMargin()
        margin = max(0, round(free / 2) - _SCROLL_BAR_ALLOWANCE)
        self.setViewportMargins(margin, 0, margin, 0)

    def resizeEvent(self, event):
        """Keep the poem centered when the window changes."""
        super().resizeEvent(event)
        self.center_content()

    def wheelEvent(self, event):
        """Ctrl + wheel zooms the whole mode; the plain wheel scrolls."""
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.zoom_requested.emit(1 if event.angleDelta().y() > 0 else -1)
            event.accept()
            return
        super().wheelEvent(event)


class ReadView(QFrame):
    """Poems of the library one after another, read in a column; Esc or Q leaves, the arrows or H and L turn the page, J and K scroll (Vim keys, also on the Russian layout)."""

    closed = pyqtSignal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("readView")
        saved = ui_state.get(_STATE_KEY) or {}
        self._zoom = saved.get("zoom", _DEFAULT_ZOOM)
        self._paper = saved.get("paper", True)
        self._paths: list[Path] = []
        self._position = 0

        self._close_button = IconButton("line/close-line.svg", "Выйти из режима чтения (Esc)")
        self._previous_button = IconButton("line/arrow-left-line.svg", "Предыдущий стих (←)")
        self._next_button = IconButton("line/arrow-right-line.svg", "Следующий стих (→)")
        self._position_label = QLabel()
        self._position_label.setObjectName("mutedLabel")
        self._smaller_button = IconButton("line/subtract-line.svg", "Мельче (Ctrl+−)")
        self._zoom_label = QLabel()
        self._zoom_label.setObjectName("mutedLabel")
        self._bigger_button = IconButton("line/add-line.svg", "Крупнее (Ctrl++)")
        self._look_button = IconButton(*(_PLAIN_LOOK if self._paper else _PAPER_LOOK))
        self._title_label = QLabel()
        self._title_label.setObjectName("readTitle")
        self._title_label.setWordWrap(True)
        self._title_label.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self._text_edit = _ReadText()
        self._text_edit.setObjectName("readText")
        self._text_edit.setReadOnly(True)
        self._text_edit.setFrameShape(QFrame.Shape.NoFrame)
        self._column = QFrame()
        self._column.setObjectName("readColumn")

        bar_layout = QHBoxLayout()
        for widget in (self._close_button, self._previous_button, self._next_button, self._position_label):
            bar_layout.addWidget(widget)
        bar_layout.addStretch()
        for widget in (
            self._smaller_button, self._zoom_label, self._bigger_button, self._look_button, ScrollEdgeButton(self._text_edit),
        ):
            bar_layout.addWidget(widget)
        self._column_layout = QVBoxLayout(self._column)
        self._column_layout.addWidget(self._title_label)
        self._column_layout.addWidget(self._text_edit, 1)
        body_layout = QHBoxLayout()
        body_layout.addStretch(1)
        body_layout.addWidget(self._column, 1000)
        body_layout.addStretch(1)
        main_layout = QVBoxLayout(self)
        main_layout.addLayout(bar_layout)
        main_layout.addLayout(body_layout, 1)

        self._close_button.clicked.connect(self.leave)
        self._previous_button.clicked.connect(lambda: self._turn(-1))
        self._next_button.clicked.connect(lambda: self._turn(1))
        self._smaller_button.clicked.connect(lambda: self._step_zoom(-1))
        self._bigger_button.clicked.connect(lambda: self._step_zoom(1))
        self._look_button.clicked.connect(self._toggle_look)
        self._text_edit.zoom_requested.connect(self._step_zoom)
        for keys in (Qt.Key.Key_Escape, "Q", "Й"):
            QShortcut(QKeySequence(keys), self, self.leave)
        for keys in (Qt.Key.Key_Left, "H", "Р"):
            QShortcut(QKeySequence(keys), self, lambda: self._turn(-1))
        for keys in (Qt.Key.Key_Right, "L", "Д"):
            QShortcut(QKeySequence(keys), self, lambda: self._turn(1))
        for keys in ("J", "О"):
            QShortcut(QKeySequence(keys), self, lambda: self._scroll(1))
        for keys in ("K", "Л"):
            QShortcut(QKeySequence(keys), self, lambda: self._scroll(-1))
        add_zoom_shortcuts(self, self._step_zoom, self._reset_zoom)
        theme_manager.theme_changed.connect(self._reload)  # a new stylesheet drops the fonts set in code
        self._apply_look()

    def start(self, paths: list[Path], current: Path | None) -> None:
        """Begin reading the poems; the one at `current` comes first, else the first."""
        self._paths = paths
        self._position = paths.index(current) if current in paths else 0
        self._show_poem()
        self._text_edit.setFocus()

    def leave(self) -> None:
        """Ask the window to close the reading mode, telling it which poem was read last."""
        self.closed.emit(self._paths[self._position] if self._paths else None)

    def _scroll(self, direction: int) -> None:
        scroll_bar = self._text_edit.verticalScrollBar()
        scroll_bar.setValue(scroll_bar.value() + direction * _SCROLL_LINES * scroll_bar.singleStep())

    def _turn(self, direction: int) -> None:
        position = self._position + direction
        if 0 <= position < len(self._paths):
            self._position = position
            self._show_poem()

    def _show_poem(self) -> None:
        if not self._paths:
            self._title_label.clear()
            self._text_edit.setPlainText("В библиотеке нет стихов")
            self._update_controls()
            return
        path = self._paths[self._position]
        try:
            poem = read_poem(path)
        except Exception:  # a damaged file must not close the reading mode
            self._title_label.setText(path.stem)
            self._text_edit.setPlainText(_UNREADABLE)
        else:
            factor = self._zoom / 100
            title_font = QFont(poem.title_font_family)
            title_font.setPointSizeF(poem.font_size * _TITLE_SCALE * factor)
            title_font.setBold(True)
            self._title_label.setFont(title_font)
            self._title_label.setText(poem.title or path.stem)
            self._title_label.setVisible(not is_text_file(path))
            load_lines(self._text_edit, _scaled(poem, factor))
            self._text_edit.center_content()
        self._update_controls()

    def _update_controls(self) -> None:
        self._previous_button.setEnabled(self._position > 0)
        self._next_button.setEnabled(self._position < len(self._paths) - 1)
        self._position_label.setText(f"{self._position + 1} / {len(self._paths)}" if self._paths else "")
        self._zoom_label.setText(f"{self._zoom}%")
        self._smaller_button.setEnabled(self._zoom > _ZOOM_RANGE[0])
        self._bigger_button.setEnabled(self._zoom < _ZOOM_RANGE[1])
        padding = round(_COLUMN_PADDING * self._zoom / 100)
        self._column_layout.setContentsMargins(padding, padding, padding, padding)
        self._column.setMaximumWidth(round(_COLUMN_WIDTH * self._zoom / 100) + 2 * padding)

    def _step_zoom(self, direction: int) -> None:
        self._set_zoom(self._zoom + direction * _ZOOM_STEP)

    def _reset_zoom(self) -> None:
        self._set_zoom(_DEFAULT_ZOOM)

    def _set_zoom(self, percent: int) -> None:
        percent = min(max(percent, _ZOOM_RANGE[0]), _ZOOM_RANGE[1])
        if percent == self._zoom:
            return
        self._zoom = percent
        self._save_state()
        self._reload()

    def _reload(self) -> None:
        """Show the poem again, for a new size or theme, at the same place."""
        scroll_bar = self._text_edit.verticalScrollBar()
        before = scroll_bar.value() / max(scroll_bar.maximum(), 1)
        self._show_poem()
        scroll_bar.setValue(round(before * scroll_bar.maximum()))

    def _toggle_look(self) -> None:
        self._paper = not self._paper
        self._save_state()
        self._apply_look()
        self._reload()  # the new style drops the fonts set in code

    def _apply_look(self) -> None:
        self._look_button.set_icon_name(*(_PLAIN_LOOK if self._paper else _PAPER_LOOK))
        for widget in (self, self._column, self._title_label, self._text_edit):
            widget.setProperty("paper", self._paper)
            widget.style().unpolish(widget)
            widget.style().polish(widget)

    def _save_state(self) -> None:
        ui_state.set(_STATE_KEY, {"zoom": self._zoom, "paper": self._paper})
