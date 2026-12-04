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
    "Automatic package installation failed.\n"
    "On Arch Linux, install compatible system packages with pacman or review the pip error above.\n"
    "Using pip with --break-system-packages can conflict with packages managed by pacman."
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
    """Install with pip, retrying only a PEP 668 refusal with its explicit override."""
    command = [sys.executable, "-m", "pip", "install", *arguments]
    try:
        result = subprocess.run(command, check=True, text=True, capture_output=True)
    except subprocess.CalledProcessError as error:
        output = f"{error.stdout or ''}\n{error.stderr or ''}".lower()
        if "externally-managed-environment" not in output and "externally managed environment" not in output:
            if error.stdout:
                print(error.stdout)
            if error.stderr:
                print(error.stderr)
            print(_MANUAL_HINT)
            raise SystemExit(1) from error
        print("The system Python is externally managed (PEP 668).")
        print("Retrying with --break-system-packages; this may conflict with pacman-managed Python packages.")
        try:
            subprocess.run(
                [sys.executable, "-m", "pip", "install", "--break-system-packages", *arguments],
                check=True,
            )
        except (subprocess.CalledProcessError, OSError) as retry_error:
            print(_MANUAL_HINT)
            raise SystemExit(1) from retry_error
    except OSError as error:
        print(f"Could not start pip: {error}")
        print(_MANUAL_HINT)
        raise SystemExit(1) from error
    else:
        if result.stdout:
            print(result.stdout)
        if result.stderr:
            print(result.stderr)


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
