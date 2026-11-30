"""Installs missing requirements before the rest of the app is imported."""
import importlib
import importlib.metadata
import re
import subprocess
import sys
from pathlib import Path

_REQUIREMENTS_FILE = Path(__file__).resolve().parents[2] / "requirements.txt"
_MANUAL_HINT = (
    "Automatic install failed (on Arch/Manjaro pip is blocked outside a virtual environment).\n"
    "Either create one:  python -m venv venv && source venv/bin/activate\n"
    "or install system packages:  sudo pacman -S python-pyqt6 python-docx"
)


def _missing_requirements() -> list[str]:
    missing = []
    for line in _REQUIREMENTS_FILE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            importlib.metadata.version(re.match(r"[A-Za-z0-9._-]+", line).group())
        except importlib.metadata.PackageNotFoundError:
            missing.append(line)
    return missing


def ensure_dependencies() -> None:
    """Install every requirement that is not installed yet, or exit with a hint."""
    missing = _missing_requirements()
    if not missing:
        return
    print("Installing missing packages:", ", ".join(missing))
    try:
        subprocess.check_call([sys.executable, "-m", "pip", "install", *missing])
    except (subprocess.CalledProcessError, OSError):
        print(_MANUAL_HINT)
        raise SystemExit(1)
    importlib.invalidate_caches()
