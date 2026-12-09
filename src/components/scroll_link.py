"""Two scroll bars kept at the same value; the one the user moves leads."""

from functools import partial

from PyQt6.QtCore import QObject
from PyQt6.QtWidgets import QScrollBar

from helpers.lifetime import is_alive


class ScrollLink(QObject):
    """Moves each bar with the other; a bar that clamps the value never pushes its own back to the leader."""

    def __init__(self, first: QScrollBar, second: QScrollBar):
        super().__init__(first)
        self._is_following = False
        first.valueChanged.connect(partial(self._follow, second))
        second.valueChanged.connect(partial(self._follow, first))

    def _follow(self, follower: QScrollBar, value: int) -> None:
        if self._is_following or not is_alive(follower):  # the other bar goes with its window
            return
        self._is_following = True
        follower.setValue(value)
        self._is_following = False
