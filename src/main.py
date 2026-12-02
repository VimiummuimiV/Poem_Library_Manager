"""Application entry point."""
import sys

from helpers.dependencies import ensure_dependencies

ensure_dependencies()  # installs missing packages, so it runs before any other third-party import

from PyQt6.QtGui import QIcon  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from helpers.data import get_resource_dir  # noqa: E402
from helpers.fonts import load_bundled_fonts  # noqa: E402
from themes.theme import theme_manager  # noqa: E402
from ui.ui_main_window import MainWindow  # noqa: E402

_APP_ID = "PoemLibraryManager"


def main() -> None:
    """Start the application."""
    if sys.platform == "win32":
        import ctypes  # Windows only: gives the taskbar the app icon instead of python.exe's

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(_APP_ID)
    application = QApplication(sys.argv)
    load_bundled_fonts()
    application.setWindowIcon(QIcon(str(get_resource_dir("icons") / "app" / "app.svg")))
    theme_manager.apply()
    window = MainWindow()
    window.show()
    sys.exit(application.exec())


if __name__ == "__main__":
    main()
