#!/usr/bin/env bash
set -euo pipefail
APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
chmod +x "${APP_DIR}/run.sh"
mkdir -p "${HOME}/.local/share/applications" "${HOME}/.local/bin"
cp "${APP_DIR}/sonor.desktop" "${HOME}/.local/share/applications/sonor.desktop"
ln -sf "${APP_DIR}/run.sh" "${HOME}/.local/bin/sonor"
echo "Installed Sonor launcher:"
echo "  App menu: ${HOME}/.local/share/applications/sonor.desktop"
echo "  Command:  sonor (via ~/.local/bin/sonor)"
