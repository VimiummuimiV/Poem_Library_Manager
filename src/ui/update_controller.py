"""Checking for updates: once a day in the background and on demand, then installing the one the user accepts."""

from PyQt6.QtCore import QObject, Qt, pyqtSignal
from PyQt6.QtWidgets import QApplication, QMessageBox, QWidget

from components.timed_progress_dialog import TimedProgressDialog
from components.toast import ToastKind, show_toast
from core.web.updater import (
    UpdateInfo,
    check_for_update,
    is_check_due,
    is_configured,
    is_development_checkout,
    relaunch_application,
    save_check_result,
    saved_update,
    stage_update,
)
from core.workers.call_worker import CallWorker
from helpers.lifetime import run_after_delay
from ui.dialogs.update_dialog import UpdateDialog

_STARTUP_DELAY_MS = 5000
_TITLE = "Обновление"
_NOTICE_DELAY_MS = 1000  # the window is on the screen by then
_NOTICE_DURATION_MS = 6000
_NOTICE = "Доступно обновление приложения"


class UpdateController(QObject):
    """Owns the update checks and the install of the window it belongs to."""

    update_found = pyqtSignal(bool)

    def __init__(self, window: QWidget):
        super().__init__(window)
        self._window = window
        self._worker: CallWorker | None = None

    def start(self) -> None:
        """Check in the background a few seconds after the start, when a check is due."""
        is_saved = saved_update() is not None
        self.update_found.emit(is_saved)
        if is_saved:
            run_after_delay(self, _NOTICE_DELAY_MS, self._announce)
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
                show_toast(
                    self._window,
                    "Репозиторий обновлений не задан (REPOSITORY в core/web/updater.py)",
                    ToastKind.WARNING,
                )
            return
        if is_development_checkout():
            if manual:
                show_toast(self._window, "Запущена рабочая копия git: обновление отключено", ToastKind.WARNING)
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
        is_news = saved_update() is None  # an update saved earlier was announced at the start
        save_check_result(info)
        self.update_found.emit(info is not None)
        if info is None:
            if manual:
                show_toast(self._window, "Установлена последняя версия", ToastKind.SUCCESS)
        elif manual:
            self._offer(info)
        elif is_news:
            self._announce()

    def _announce(self) -> None:
        show_toast(self._window, _NOTICE, ToastKind.UPDATE, _NOTICE_DURATION_MS)

    def _offer(self, info: UpdateInfo) -> None:
        if UpdateDialog(info, self._window).exec():
            self._install(info)

    def _install(self, info: UpdateInfo) -> None:
        progress = TimedProgressDialog("Скачивание обновления…", 0, self._window)
        self._worker = CallWorker(lambda: stage_update(info))
        self._worker.done.connect(lambda _result, error: self._on_staged(progress, error))
        self._worker.start()
        progress.exec()

    def _on_staged(self, progress: TimedProgressDialog, error: str) -> None:
        self._worker.wait()
        progress.accept()
        if error:
            QMessageBox.warning(self._window, _TITLE, f"Не удалось скачать обновление: {error}")
            return
        # closing saves the open poem and the session; the files are replaced by the next start, which this one begins
        if not self._window.close():
            return
        relaunch_application()
        QApplication.quit()
