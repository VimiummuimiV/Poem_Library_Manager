#!/usr/bin/env bash
# Poem Library uninstaller (Linux). Removes shortcuts, the log, the virtual environment
# and the project folder (including this script). Your poems are never touched; settings, exports
# and backups are kept unless you agree to delete them.
#
# Usage: bash uninstall.sh

set -uo pipefail

ask() {
    local answer
    read -r -p "$1 [y/N] " answer
    [[ "${answer,,}" == y* ]]
}

# Everything runs inside one function so bash has read the whole script before the folder is deleted
main() {
    local root documents_dir desktop_dir log_dir data_dir
    root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
    documents_dir="$(xdg-user-dir DOCUMENTS 2> /dev/null || echo "$HOME/Documents")"
    desktop_dir="$(xdg-user-dir DESKTOP 2> /dev/null || echo "$HOME/Desktop")"
    log_dir="${XDG_STATE_HOME:-$HOME/.local/state}/Poem_Library_Manager"

    if [[ ! -f "$root/src/main.py" || ! -d "$root/scripts/launchers" || "$root" == "/" || "$root" == "$HOME" ]]; then
        echo "ERROR: $root does not look like the Poem Library folder, nothing was removed." >&2
        return 1
    fi

    echo "This removes Poem Library: shortcuts, log and the project folder:"
    echo "  $root"
    ask "Continue?" || { echo "Cancelled."; return 0; }

    echo "==> Stopping Poem Library"
    pkill -f "$root/src/main.py" 2> /dev/null && sleep 1

    echo "==> Removing shortcuts and log"
    rm -f -- "$HOME/.local/share/applications/Poem_Library_Manager.desktop" "$desktop_dir/Poem_Library_Manager.desktop"
    rm -rf -- "$log_dir"
    command -v update-desktop-database > /dev/null && update-desktop-database "$HOME/.local/share/applications" 2> /dev/null
    command -v kbuildsycoca6 > /dev/null && kbuildsycoca6 > /dev/null 2>&1

    for data_dir in "$documents_dir/Poem_Library_Manager_Data" "$documents_dir/PoemLibrary_Data" "$HOME/PoemLibrary_Data"; do
        if [[ -d "$data_dir" ]] && ask "Also delete settings, exports and backups in $data_dir?"; then
            rm -rf -- "$data_dir"
            echo "==> Deleted $data_dir"
        fi
    done

    cd "$HOME" || return 1
    if ask "Delete the project folder $root (including the virtual environment)?"; then
        rm -rf -- "$root"
        echo "==> Project folder deleted"
    else
        echo "==> Project folder kept"
    fi

    echo "Done. System packages were left installed."
}

main "$@"
exit $?
