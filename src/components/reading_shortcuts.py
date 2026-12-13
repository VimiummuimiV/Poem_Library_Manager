"""The keys of reading poems, shared by the reading mode and the review: leave, turn to another poem and scroll."""

from collections.abc import Callable
from functools import partial

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QWidget

from components.hotkeys import NO_MODIFIER, add_hotkey

# For the tooltips of the buttons that do the same.
LEAVE_KEYS = "Esc, Q"
PREVIOUS_KEYS = "←, H"
NEXT_KEYS = "→, L"


def add_reading_shortcuts(
    owner: QWidget,
    leave: Callable[[], None],
    turn: Callable[[int], None],
    scroll: Callable[[int], None],
) -> None:
    """Call leave on Esc and Q, turn(-1) or turn(1) on the side arrows and H L, scroll(1) or scroll(-1) on J K; a held
    key repeats. Only Esc works while text is typed.
    """
    add_hotkey(owner, NO_MODIFIER, Qt.Key.Key_Escape, leave)
    add_hotkey(owner, NO_MODIFIER, Qt.Key.Key_Q, leave, outside_text=True)
    for key, action in (
        (Qt.Key.Key_Left, partial(turn, -1)),
        (Qt.Key.Key_H, partial(turn, -1)),
        (Qt.Key.Key_Right, partial(turn, 1)),
        (Qt.Key.Key_L, partial(turn, 1)),
        (Qt.Key.Key_J, partial(scroll, 1)),
        (Qt.Key.Key_K, partial(scroll, -1)),
    ):
        add_hotkey(owner, NO_MODIFIER, key, action, repeat=True, outside_text=True)
