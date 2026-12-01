"""Installs missing or damaged requirements before the rest of the app is imported."""
import csv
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


def _is_damaged(distribution: importlib.metadata.Distribution) -> bool:
    """True when Python files of an installed package are gone (another package removed shared files)."""
    # distribution.files hides missing files since Python 3.12, so the RECORD list is read directly
    names = (row[0] for row in csv.reader((distribution.read_text("RECORD") or "").splitlines()) if row)
    return any(name.endswith(".py") and not Path(distribution.locate_file(name)).exists() for name in names)


def _broken_requirements() -> tuple[list[str], list[str]]:
    """Return the requirements that are not installed and those whose files are damaged."""
    missing, damaged = [], []
    for line in _REQUIREMENTS_FILE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            distribution = importlib.metadata.distribution(re.match(r"[A-Za-z0-9._-]+", line).group())
        except importlib.metadata.PackageNotFoundError:
            missing.append(line)
            continue
        if _is_damaged(distribution):
            damaged.append(line)
    return missing, damaged


def _install(arguments: list[str]) -> None:
    try:
        subprocess.check_call([sys.executable, "-m", "pip", "install", *arguments])
    except (subprocess.CalledProcessError, OSError):
        print(_MANUAL_HINT)
        raise SystemExit(1)


def ensure_dependencies() -> None:
    """Check every requirement on each start; install or repair what is needed."""
    missing, damaged = _broken_requirements()
    if missing:
        print("Installing missing packages:", ", ".join(missing))
        _install(missing)
    if damaged:
        print("Repairing damaged packages:", ", ".join(damaged))
        _install(["--force-reinstall", "--no-deps", *damaged])
    if missing or damaged:
        importlib.invalidate_caches()
