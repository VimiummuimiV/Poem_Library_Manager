"""Application entry point."""
import sys

from helpers.dependencies import ensure_dependencies

_APP_ID = "Poem_Library_Manager"


def main() -> None:
    """Install the missing packages, then start the application."""
    ensure_dependencies()
    # imported only now: these modules need the packages that the line above may have just installed
    from PyQt6.QtGui import QIcon
    from PyQt6.QtWidgets import QApplication

    from components.dialog_fitter import DialogFitter
    from core.web.updater import apply_pending_update, relaunch_application
    from helpers.data import get_resource_dir
    from helpers.fonts import load_bundled_fonts
    from themes.theme import theme_manager
    from ui.ui_main_window import MainWindow

    if apply_pending_update():
        relaunch_application()
        return
    if sys.platform == "win32":
        import ctypes  # Windows only: gives the taskbar the app icon instead of python.exe's

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(_APP_ID)
    application = QApplication(sys.argv)
    load_bundled_fonts()
    application.installEventFilter(DialogFitter(application))
    application.setDesktopFileName("Poem_Library_Manager")  # ties the window to its desktop entry on Linux
    application.setWindowIcon(QIcon(str(get_resource_dir("icons") / "app" / "app.svg")))
    theme_manager.apply()
    window = MainWindow()
    window.show()
    sys.exit(application.exec())


if __name__ == "__main__":
    main()
