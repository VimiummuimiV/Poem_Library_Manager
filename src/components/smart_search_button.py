"""The switch of the smart search, one setting for the library search and the search in a poem."""

from PyQt6.QtCore import QObject, pyqtSignal

from components.icon_button import IconButton
from settings.config import config


class _SharedSetting(QObject):
    changed = pyqtSignal(bool)


_shared = _SharedSetting()


class SmartSearchButton(IconButton):
    """A checkable button that stores smart_search; every such button follows the others."""

    def __init__(self, parent=None):
        super().__init__("fill/magic-fill.svg", "", checkable=True, parent=parent)
        self.setChecked(config.get("smart_search"))
        self._update_tooltip()
        self.toggled.connect(self._store)
        _shared.changed.connect(self.setChecked)

    def _store(self, checked: bool) -> None:
        config.set("smart_search", checked)
        self._update_tooltip()
        _shared.changed.emit(checked)

    def _update_tooltip(self) -> None:
        state = "включён" if self.isChecked() else "выключен"
        self.setToolTip(f"Умный поиск: {state}. Не различает регистр, диакритику и письмо (кириллица ⇄ латиница)")
