"""A list of poems with check boxes whose order is changed by dragging or with the arrow buttons."""

from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QAbstractItemView, QHBoxLayout, QListWidget, QListWidgetItem, QVBoxLayout, QWidget

from components.auto_repeat import repeat_while_held
from components.icon_button import IconButton


class PoemOrderList(QWidget):
    """Poem files in an order chosen by the user."""

    def __init__(self, root: Path, parent=None):
        super().__init__(parent)
        self._root = root
        self.list = QListWidget()
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.list.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.list.setDefaultDropAction(Qt.DropAction.MoveAction)
        up_button = IconButton("fill/arrow-up-s-fill.svg", "Выше")
        down_button = IconButton("fill/arrow-down-s-fill.svg", "Ниже")
        all_button = IconButton("fill/check-double-fill.svg", "Отметить все / снять все")
        self.buttons_layout = QVBoxLayout()
        for button in (up_button, down_button, all_button):
            self.buttons_layout.addWidget(button)
        self.buttons_layout.addStretch()
        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.addWidget(self.list, 1)
        main_layout.addLayout(self.buttons_layout)

        up_button.clicked.connect(lambda: self._move_selected(-1))
        down_button.clicked.connect(lambda: self._move_selected(1))
        all_button.clicked.connect(self._toggle_all)
        repeat_while_held(up_button, down_button)

    def add_paths(self, paths: list[Path]) -> None:
        """Append the poems that are not listed yet, checked."""
        listed = set(self._paths(lambda item: True))
        for path in paths:
            if path in listed:
                continue
            shown = path.relative_to(self._root) if path.is_relative_to(self._root) else path
            item = QListWidgetItem(str(shown.with_suffix("")))
            item.setData(Qt.ItemDataRole.UserRole, path)
            item.setToolTip(str(path))
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked)
            self.list.addItem(item)

    def checked_paths(self) -> list[Path]:
        """The checked poems from top to bottom."""
        return self._paths(lambda item: item.checkState() == Qt.CheckState.Checked)

    def unchecked_paths(self) -> list[Path]:
        """The poems left out."""
        return self._paths(lambda item: item.checkState() != Qt.CheckState.Checked)

    def _paths(self, wanted) -> list[Path]:
        items = (self.list.item(row) for row in range(self.list.count()))
        return [item.data(Qt.ItemDataRole.UserRole) for item in items if wanted(item)]

    def _move_selected(self, step: int) -> None:
        rows = sorted((self.list.row(item) for item in self.list.selectedItems()), reverse=step > 0)
        if not rows or not 0 <= rows[0] + step < self.list.count():
            return
        for row in rows:
            item = self.list.takeItem(row)
            self.list.insertItem(row + step, item)
            item.setSelected(True)
        self.list.scrollToItem(self.list.item(rows[0] + step))

    def _toggle_all(self) -> None:
        state = Qt.CheckState.Unchecked if not self.unchecked_paths() else Qt.CheckState.Checked
        for row in range(self.list.count()):
            self.list.item(row).setCheckState(state)
