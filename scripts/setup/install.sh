#!/usr/bin/env bash
# Poem Library installer (Linux). Made for Arch / Manjaro; on other distros use --skip-system
# and install python (3.10+) and xdg-utils yourself.
#
# Usage: bash install.sh [--skip-system]

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
VENV="$ROOT/.venv"
LOG_FILE="$ROOT/install_log.txt"
ICON_FILE="$ROOT/src/icons/app/app.svg"
APPLICATIONS_DIR="$HOME/.local/share/applications"
DESKTOP_NAME="Poem_Library_Manager.desktop"
DESKTOP_ENTRY="$APPLICATIONS_DIR/$DESKTOP_NAME"
MIN_PYTHON_MAJOR=3
MIN_PYTHON_MINOR=10
SYSTEM_PACKAGES=(python xdg-utils xcb-util-cursor)

exec > >(tee "$LOG_FILE") 2>&1

info() { echo "==> $*"; }
warn() { echo "!!  $*" >&2; }
die() { echo "ERROR: $*" >&2; exit 1; }

SKIP_SYSTEM=0
[[ "${1:-}" == "--skip-system" ]] && SKIP_SYSTEM=1

info "Installation started at $(date)"
(( EUID != 0 )) || die "Run as a normal user, not root (sudo is requested only where needed)."
[[ -f "$ROOT/requirements.txt" ]] || die "requirements.txt not found in $ROOT"
[[ -f "$ROOT/src/main.py" ]] || die "src/main.py not found in $ROOT"

install_system_packages() {
    if (( SKIP_SYSTEM )); then
        info "Skipping system packages (--skip-system)"
        return
    fi
    if ! command -v pacman > /dev/null; then
        warn "pacman not found. Install manually: python (3.10+), xdg-utils, and the Qt xcb libraries (xcb-util-cursor)."
        return
    fi
    info "Installing system packages: ${SYSTEM_PACKAGES[*]}"
    sudo pacman -S --needed --noconfirm "${SYSTEM_PACKAGES[@]}"
}

check_python() {
    command -v python3 > /dev/null || die "python3 not found"
    python3 -c "import sys; sys.exit(sys.version_info < ($MIN_PYTHON_MAJOR, $MIN_PYTHON_MINOR))" \
        || die "Python $MIN_PYTHON_MAJOR.$MIN_PYTHON_MINOR or newer is required (found $(python3 -V))"
    info "Using $(python3 -V)"
}

install_python_packages() {
    info "Creating virtual environment in $VENV"
    python3 -m venv "$VENV"
    "$VENV/bin/python" -m pip install --upgrade pip
    info "Installing Python packages from requirements.txt"
    "$VENV/bin/python" -m pip install -r "$ROOT/requirements.txt"
    "$VENV/bin/python" -c "import PyQt6.QtWidgets, docx" \
        || warn "PyQt6 or python-docx could not be imported, see the messages above"
}

create_shortcuts() {
    chmod +x "$ROOT/scripts/launchers/launcher.sh" "$ROOT/scripts/setup/install.sh" "$ROOT/scripts/setup/uninstall.sh" 2> /dev/null || true
    mkdir -p "$APPLICATIONS_DIR"
    cat > "$DESKTOP_ENTRY" << DESKTOP
[Desktop Entry]
Type=Application
Name=Poem Library
Comment=Poem library: duplicates, DOCX editor and export
Exec=bash "$ROOT/scripts/launchers/launcher.sh"
Icon=$ICON_FILE
Terminal=false
Categories=Office;Utility;
StartupWMClass=Poem_Library_Manager
DESKTOP
    chmod +x "$DESKTOP_ENTRY"
    info "Application menu entry created: $DESKTOP_ENTRY"

    local desktop_dir
    desktop_dir="$(xdg-user-dir DESKTOP 2> /dev/null || echo "$HOME/Desktop")"
    if [[ -d "$desktop_dir" && ! -e "$desktop_dir/$DESKTOP_NAME" ]]; then
        cp "$DESKTOP_ENTRY" "$desktop_dir/$DESKTOP_NAME"
        chmod +x "$desktop_dir/$DESKTOP_NAME"
        info "Desktop shortcut created: $desktop_dir/$DESKTOP_NAME"
    fi

    command -v update-desktop-database > /dev/null && update-desktop-database "$APPLICATIONS_DIR" || true
    command -v kbuildsycoca6 > /dev/null && kbuildsycoca6 > /dev/null 2>&1 || true
}

install_system_packages
check_python
install_python_packages
create_shortcuts

info "Installation finished at $(date)"
echo
echo "Start Poem Library from the application menu or with: bash \"$ROOT/scripts/launchers/launcher.sh\""
echo "Log file: $LOG_FILE"
