#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Installs Squawk for the current user on Linux (no root needed). Windows: install.ps1.
#   ~/.local/share/squawk/{app,venv}   program files and virtualenv
#   ~/.local/bin/squawk                launcher
#   ~/.local/share/applications/squawk.desktop  + icon
# Usage: ./install.sh            install or update
#        ./install.sh --uninstall
set -euo pipefail

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
PREFIX="$DATA/squawk"
BIN="$HOME/.local/bin"
APPS="$DATA/applications"
ICONS="$DATA/icons/hicolor/scalable/apps"
PY="${PYTHON:-python3}"

if [[ "${1:-}" == "--uninstall" ]]; then
  # program, launcher, menu entry, plus the web engine profile and tile cache
  rm -rf "$PREFIX" "$BIN/squawk" "$APPS/squawk.desktop" "$ICONS/squawk.svg" \
         "$DATA/Squawk" "${XDG_CACHE_HOME:-$HOME/.cache}/Squawk"
  [[ -d "$APPS" ]] && command -v update-desktop-database >/dev/null && update-desktop-database "$APPS" || true
  echo "Squawk removed. Settings remain in ~/.config/Squawk/."
  exit 0
fi

"$PY" -c 'import sys; sys.exit(sys.version_info < (3, 10))' \
  || { echo "Python 3.10+ is required ($PY)." >&2; exit 1; }

echo "==> Copying program files to $PREFIX/app"
mkdir -p "$PREFIX"
rm -rf "$PREFIX/app"
mkdir -p "$PREFIX/app"
cp -r "$SRC/squawk" "$SRC/web" "$SRC/packaging" "$SRC/LICENSE" "$PREFIX/app/"
mkdir -p "$PREFIX/app/tests"
cp -r "$SRC/tests/fixtures" "$PREFIX/app/tests/"   # used by --mock
find "$PREFIX/app" -name __pycache__ -prune -exec rm -rf {} +

# Re-use a system PySide6 that already has QtWebEngine (e.g. Arch: pyside6 + qt6-webengine),
# otherwise install everything from PyPI into the venv.
if "$PY" -c 'from PySide6 import QtWebEngineWidgets' 2>/dev/null; then
  echo "==> Using the system PySide6 (QtWebEngine found)"
  VENV_OPTS=(--system-site-packages)
else
  echo "==> System PySide6 with QtWebEngine not found; installing PySide6 from PyPI"
  VENV_OPTS=()
fi
rm -rf "$PREFIX/venv"
"$PY" -m venv "${VENV_OPTS[@]}" "$PREFIX/venv"
"$PREFIX/venv/bin/python" -m pip install --quiet --upgrade pip
"$PREFIX/venv/bin/python" -m pip install --quiet --only-binary=:all: -r "$SRC/requirements.txt"

echo "==> Writing launcher $BIN/squawk"
mkdir -p "$BIN"
cat > "$BIN/squawk" <<LAUNCH
#!/bin/sh
# If the map stays blank on your GPU, start with: QTWEBENGINE_CHROMIUM_FLAGS="--disable-gpu" squawk
cd "$PREFIX/app" && exec "$PREFIX/venv/bin/python" -m squawk "\$@"
LAUNCH
chmod +x "$BIN/squawk"

echo "==> Installing menu entry and icon"
mkdir -p "$APPS" "$ICONS"
sed "s|^Exec=.*|Exec=$BIN/squawk|" "$SRC/packaging/squawk.desktop" > "$APPS/squawk.desktop"
cp "$SRC/packaging/squawk.svg" "$ICONS/squawk.svg"
command -v update-desktop-database >/dev/null && update-desktop-database "$APPS" || true
[[ -f "$DATA/icons/hicolor/index.theme" ]] && command -v gtk-update-icon-cache >/dev/null \
  && gtk-update-icon-cache -q "$DATA/icons/hicolor" || true

echo "Done. Start Squawk from your app menu or run: squawk"
case ":$PATH:" in *":$BIN:"*) ;; *) echo "Note: $BIN is not on your PATH." ;; esac
