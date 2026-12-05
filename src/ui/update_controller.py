"""Checking for updates: once a day in the background and on demand, then installing the one the user accepts."""
from PyQt6.QtCore import QObject, Qt, pyqtSignal
from PyQt6.QtWidgets import QApplication, QMessageBox, QProgressDialog, QWidget

from core.web.updater import (
    UpdateInfo, check_for_update, is_check_due, is_configured, is_development_checkout, relaunch_application,
    save_check_result, saved_update, stage_update,
)
from core.workers.call_worker import CallWorker
from helpers.elapsed import ElapsedClock
from helpers.lifetime import run_after_delay
from ui.dialogs.update_dialog import UpdateDialog

_STARTUP_DELAY_MS = 5000
_TITLE = "Обновление"


class UpdateController(QObject):
    """Owns the update checks and the install of the window it belongs to."""

    update_found = pyqtSignal(bool)

    def __init__(self, window: QWidget):
        super().__init__(window)
        self._window = window
        self._worker: CallWorker | None = None

    def start(self) -> None:
        """Check in the background a few seconds after the start, when a check is due."""
        self.update_found.emit(saved_update() is not None)
        if is_check_due():
            run_after_delay(self, _STARTUP_DELAY_MS, lambda: self._check(manual=False))

    def on_button(self) -> None:
        """Show the update found earlier, or check now."""
        if (info := saved_update()) is not None:
            self._offer(info)
        else:
            self._check(manual=True)

    def _check(self, manual: bool) -> None:
        if self._worker is not None and self._worker.isRunning():
            return
        if not is_configured():
            if manual:
                QMessageBox.information(self._window, _TITLE, "Репозиторий обновлений не задан (REPOSITORY в core/web/updater.py).")
            return
        if is_development_checkout():
            if manual:
                QMessageBox.information(self._window, _TITLE, "Запущена рабочая копия git: обновление отключено.")
            return
        self._worker = CallWorker(check_for_update)
        self._worker.done.connect(lambda info, error: self._on_checked(info, error, manual))
        self._worker.start()
        if manual:
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)

    def _on_checked(self, info: UpdateInfo | None, error: str, manual: bool) -> None:
        self._worker.wait()
        if manual:
            QApplication.restoreOverrideCursor()
        if error:
            if manual:
                QMessageBox.warning(self._window, _TITLE, f"Не удалось проверить обновления: {error}")
            return
        save_check_result(info)
        self.update_found.emit(info is not None)
        if info is not None and manual:
            self._offer(info)
        elif info is None and manual:
            QMessageBox.information(self._window, _TITLE, "Установлена последняя версия.")

    def _offer(self, info: UpdateInfo) -> None:
        if UpdateDialog(info, self._window).exec():
            self._install(info)

    def _install(self, info: UpdateInfo) -> None:
        progress = QProgressDialog("Скачивание обновления…", "", 0, 0, self._window)
        progress.setCancelButton(None)
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setMinimumDuration(0)
        clock = ElapsedClock(progress)
        clock.show_in(progress.setLabelText, "Скачивание обновления…")
        self._worker = CallWorker(lambda: stage_update(info))
        self._worker.done.connect(lambda _result, error: self._on_staged(progress, error))
        self._worker.start()
        progress.exec()
        clock.stop()

    def _on_staged(self, progress: QProgressDialog, error: str) -> None:
        self._worker.wait()
        progress.accept()
        if error:
            QMessageBox.warning(self._window, _TITLE, f"Не удалось скачать обновление: {error}")
            return
        # the files are replaced by the next start, which this one begins
        relaunch_application()
        QApplication.quit()
