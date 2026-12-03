#!/usr/bin/env bash
# Poem Library launcher (Linux): starts the app detached from the terminal, so no console window stays open.

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
PYTHON="$ROOT/.venv/bin/python"
[[ -x "$PYTHON" ]] || PYTHON="$(command -v python3 || true)"

if [[ -z "$PYTHON" ]]; then
    echo "Python not found. Run scripts/setup/install.sh first." >&2
    exit 1
fi

LOG_DIR="${XDG_STATE_HOME:-$HOME/.local/state}/Poem_Library_Manager"
mkdir -p "$LOG_DIR"

cd "$ROOT" || exit 1
nohup "$PYTHON" "$ROOT/src/main.py" > "$LOG_DIR/launcher.log" 2>&1 < /dev/null &
disown
