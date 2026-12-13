"""Reading mode: the poems of the library one at a time on the same sheets as the other desks; no typing, but letters
and words can be replaced.
"""

from functools import partial
from pathlib import Path

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout

from components.auto_repeat import repeat_while_held
from components.hotkeys import CONTROL, NO_MODIFIER, add_hotkey
from components.icon_button import IconButton
from components.scroll_edge_button import ScrollEdgeButton
from components.toast import copy_text_with_toast
from components.zoom_shortcuts import add_zoom_shortcuts
from core.models import Line, PoemDocument, Run
from ui.dialogs.print_dialog import print_files
from ui.library.sheet.poem_sheet import PoemSheet
from ui.library.sheet.sheet_area import SheetArea

_SCROLL_LINES = 3
_UNREADABLE = "Не удалось прочитать файл"
_NO_POEMS = "В библиотеке нет стихов"


class ReadView(QFrame):
    """Poems of the library one after another on pages of the page settings; Esc or Q leaves, the arrows or H and L
    turn the poem, J and K scroll (Vim keys, also on the Russian layout); a held key or button repeats.
    """

    closed = pyqtSignal(object)
    files_changed = pyqtSignal()
    status_message = pyqtSignal(str, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("readView")
        self._paths: list[Path] = []
        self._position = 0
        self._touched = False

        self._close_button = IconButton("fill/close-fill.svg", "Выйти из режима чтения (Esc)")
        self._previous_button = IconButton("fill/arrow-left-fill.svg", "Предыдущий стих (←)")
        self._next_button = IconButton("fill/arrow-right-fill.svg", "Следующий стих (→)")
        copy_button = IconButton("line/clipboard-line.svg", "Скопировать весь стих с названием")
        print_button = IconButton("line/printer-line.svg", "Печать стиха (Ctrl+P)")
        self._position_label = QLabel()
        self._position_label.setObjectName("mutedLabel")
        self._sheet = PoemSheet()
        self._sheet.saved.connect(self._mark_touched)
        self._sheet.renamed.connect(self._on_renamed)
        self._sheet.status_message.connect(self.status_message)
        self._area = SheetArea("read_zoom")
        self._area.add_sheet(self._sheet)

        bar_layout = QHBoxLayout()
        for widget in (
            self._close_button,
            self._previous_button,
            self._next_button,
            copy_button,
            print_button,
            self._position_label,
        ):
            bar_layout.addWidget(widget)
        bar_layout.addStretch()
        bar_layout.addWidget(ScrollEdgeButton(self._area.scroll_bars()[1]))
        main_layout = QVBoxLayout(self)
        main_layout.addLayout(bar_layout)
        main_layout.addWidget(self._area, 1)

        self._close_button.clicked.connect(self.leave)
        copy_button.clicked.connect(self._copy_poem)
        print_button.clicked.connect(self._print_poem)
        add_hotkey(self, CONTROL, Qt.Key.Key_P, self._print_poem, window_wide=True)
        self._previous_button.clicked.connect(lambda: self._turn(-1))
        self._next_button.clicked.connect(lambda: self._turn(1))
        repeat_while_held(self._previous_button, self._next_button)
        add_zoom_shortcuts(
            self, self._area.step_zoom, self._area.reset_zoom, self._area.fit_width, self._area.toggle_flow
        )
        for key in (Qt.Key.Key_Escape, Qt.Key.Key_Q):
            add_hotkey(self, NO_MODIFIER, key, self.leave)
        for key in (Qt.Key.Key_Left, Qt.Key.Key_H):
            add_hotkey(self, NO_MODIFIER, key, partial(self._turn, -1), repeat=True)
        for key in (Qt.Key.Key_Right, Qt.Key.Key_L):
            add_hotkey(self, NO_MODIFIER, key, partial(self._turn, 1), repeat=True)
        add_hotkey(self, NO_MODIFIER, Qt.Key.Key_J, partial(self._scroll, 1), repeat=True)
        add_hotkey(self, NO_MODIFIER, Qt.Key.Key_K, partial(self._scroll, -1), repeat=True)

    def start(self, paths: list[Path], current: Path | None, root: Path) -> None:
        """Begin reading the poems of the library folder `root`; the one at `current` comes first, else the first."""
        self._paths = paths
        self._position = paths.index(current) if current in paths else 0
        self._touched = False
        self._sheet.root = root
        self._show_poem()
        self._area.setFocus()

    def leave(self) -> None:
        """Save the corrections and ask the window to close the reading mode, telling it which poem was read last."""
        if not self._sheet.commit():
            return
        if self._touched:
            self.files_changed.emit()
        self.closed.emit(self._paths[self._position] if self._paths else None)

    def apply_page_setup(self) -> None:
        """Show the page size and margins of the settings on the sheet."""
        self._sheet.apply_page_setup()

    def _print_poem(self) -> None:
        # a sheet without a file holds only a message about an empty library or an unreadable file
        source = self._sheet.print_source() if self._sheet.path else PoemDocument("")
        if source is not None:
            print_files(self, [source])

    def _copy_poem(self) -> None:
        # a sheet without a file holds only a message about an empty library or an unreadable file
        text = self._sheet.current_poem().plain_text if self._sheet.path else ""
        copy_text_with_toast(self, text, "Стих скопирован")

    def _scroll(self, direction: int) -> None:
        scroll_bar = self._area.scroll_bars()[1]
        scroll_bar.setValue(scroll_bar.value() + direction * _SCROLL_LINES * scroll_bar.singleStep())

    def _turn(self, direction: int) -> None:
        position = self._position + direction
        if 0 <= position < len(self._paths) and self._sheet.commit():
            self._position = position
            self._show_poem()

    def _mark_touched(self) -> None:
        self._touched = True

    def _on_renamed(self, old: Path, new: Path) -> None:
        """A correction changed the name of the file; the list follows it."""
        self._paths[self._paths.index(old)] = new

    def _show_poem(self) -> None:
        if not self._paths:
            self._sheet.show_poem(PoemDocument(_NO_POEMS), True)
        else:
            path = self._paths[self._position]
            if self._sheet.load(path):
                self._sheet.lock_for_reading()
            else:  # a damaged file must not close the reading mode
                self._sheet.show_poem(PoemDocument(path.stem, [Line((Run(_UNREADABLE),))]), True)
        self._area.show_sheet(self._sheet)
        self._update_controls()

    def _update_controls(self) -> None:
        self._previous_button.setEnabled(self._position > 0)
        self._next_button.setEnabled(self._position < len(self._paths) - 1)
        self._position_label.setText(f"{self._position + 1} / {len(self._paths)}" if self._paths else "")
