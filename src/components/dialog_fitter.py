"""Makes every dialog wide enough for its buttons."""
from functools import partial

from PyQt6.QtCore import QEvent, QObject, QTimer
from PyQt6.QtWidgets import QDialog, QMessageBox, QPushButton


class DialogFitter(QObject):
    """The style adds padding to the buttons after a dialog computed its size, so the text of the buttons is cut: size it again."""

    def eventFilter(self, watched, event):
        """After a dialog is shown, fit it once the style is applied."""
        if event.type() == QEvent.Type.Show and isinstance(watched, QDialog) and watched.isWindow():
            timer = QTimer(watched)  # a child of the dialog, so it goes away with it
            timer.setSingleShot(True)
            timer.timeout.connect(partial(self._fit, watched))
            timer.start(0)
        return False

    def _fit(self, dialog: QDialog) -> None:
        for button in dialog.findChildren(QPushButton):
            button.setMinimumWidth(button.sizeHint().width())
        if dialog.layout() is not None:
            dialog.layout().invalidate()
        if isinstance(dialog, QMessageBox):
            dialog.adjustSize()
        else:
            dialog.resize(dialog.size().expandedTo(dialog.minimumSizeHint()))
