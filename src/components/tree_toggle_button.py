"""The button that hides or shows the file tree of the library; it shows what the next click does."""

from components.icon_button import IconButton

_HIDE_TREE = ("fill/sidebar-fold-fill.svg", "Скрыть дерево файлов (Ctrl+E)")
_SHOW_TREE = ("fill/sidebar-unfold-fill.svg", "Показать дерево файлов (Ctrl+E)")


class TreeToggleButton(IconButton):
    """Hides the file tree while it is shown, shows it while it is hidden."""

    def __init__(self):
        super().__init__(*_HIDE_TREE)

    def show_state(self, tree_shown: bool) -> None:
        """Follow the file tree: the icon and tooltip of the next click."""
        self.set_icon_name(*(_HIDE_TREE if tree_shown else _SHOW_TREE))
