"""Poem Library launcher (Windows): double-click it to start the app without a console window."""
import os
import sys
import tempfile
from pathlib import Path

_SOURCE_ROOT = Path(__file__).resolve().parents[2] / "src"
_LOG_FOLDER = Path(os.environ.get("LOCALAPPDATA", tempfile.gettempdir())) / "Poem_Library_Manager"


def run() -> None:
    """Send the output to a log file (pythonw has none) and start the application."""
    _LOG_FOLDER.mkdir(parents=True, exist_ok=True)
    sys.stdout = sys.stderr = open(_LOG_FOLDER / "launcher.log", "w", encoding="utf-8", buffering=1)
    sys.path.insert(0, str(_SOURCE_ROOT))
    from main import main

    main()


if __name__ == "__main__":
    run()
