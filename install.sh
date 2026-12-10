#!/usr/bin/env bash
# install.sh: add Terminal Launcher to the app menu (user-level only, no sudo).
# Usage: bash install.sh            install or update (also replaces the old "Claude Launcher" entry)
#        bash install.sh remove     remove the menu entry and the start-at-login entry (keeps your list)
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"

if [ "$(uname -s)" = Darwin ]; then   # macOS: a small app in ~/Applications instead of a menu entry
  APP="$HOME/Applications/Terminal Launcher.app"
  AGENT="$HOME/Library/LaunchAgents/net.vyechi.TerminalLauncher.plist"
  if [ "${1:-install}" = remove ]; then
    rm -rf "$APP" "$AGENT"
    echo "Removed the app and the start-at-login entry (your list in ~/.config/terminal-launcher is kept)."
    exit 0
  fi
  PY=""   # the Python that has GTK 4 and libadwaita (Homebrew's, after: brew install gtk4 libadwaita pygobject3)
  for p in "$(brew --prefix 2>/dev/null)/bin/python3" /opt/homebrew/bin/python3 /usr/local/bin/python3 "$(command -v python3)"; do
    if [ -x "$p" ] && "$p" -c 'import gi; gi.require_version("Gtk", "4.0"); gi.require_version("Adw", "1")' 2>/dev/null; then
      PY="$p"; break
    fi
  done
  if [ -z "$PY" ]; then
    echo "No Python with GTK 4 and libadwaita found. Install them first:"
    echo "  brew install gtk4 libadwaita pygobject3 py3cairo"
    exit 1
  fi
  mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
  cat > "$APP/Contents/Info.plist" << PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>Terminal Launcher</string>
  <key>CFBundleIdentifier</key><string>net.vyechi.TerminalLauncher</string>
  <key>CFBundleExecutable</key><string>terminal-launcher</string>
  <key>CFBundleIconFile</key><string>terminal-launcher</string>
  <key>CFBundlePackageType</key><string>APPL</string>
</dict></plist>
PLIST
  printf '#!/bin/bash\nexec %q %q "$@"\n' "$PY" "$HERE/terminal-launcher.py" > "$APP/Contents/MacOS/terminal-launcher"
  chmod +x "$APP/Contents/MacOS/terminal-launcher"
  # The icon, if macOS's own tools can turn the SVG into an .icns (otherwise it keeps a plain icon)
  T="$(mktemp -d)"
  if qlmanage -t -s 1024 -o "$T" "$HERE/assets/terminal-launcher.svg" >/dev/null 2>&1; then
    mkdir -p "$T/icon.iconset"
    for s in 16 32 128 256 512; do
      sips -z $s $s "$T/terminal-launcher.svg.png" --out "$T/icon.iconset/icon_${s}x${s}.png" >/dev/null 2>&1 || true
      sips -z $((s * 2)) $((s * 2)) "$T/terminal-launcher.svg.png" --out "$T/icon.iconset/icon_${s}x${s}@2x.png" >/dev/null 2>&1 || true
    done
    iconutil -c icns "$T/icon.iconset" -o "$APP/Contents/Resources/terminal-launcher.icns" 2>/dev/null || true
  fi
  rm -rf "$T"
  "$PY" - "$HERE/terminal-launcher.py" << 'PY'
import importlib.util, sys
spec = importlib.util.spec_from_file_location("tl", sys.argv[1]); tl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tl)
tl.sync_autostart(tl.load_sessions())
PY
  echo "Installed: $APP"
  echo "Open \"Terminal Launcher\" from Launchpad or Spotlight. The first time it opens Terminal or iTerm2,"
  echo "macOS asks whether it may control that app: allow it."
  exit 0
fi
APPS="$HOME/.local/share/applications"
DESK="$APPS/net.vyechi.TerminalLauncher.desktop"
OLD_DESK="$APPS/net.vyechi.ClaudeLauncher.desktop"            # from before the rename
AUTOSTART="${XDG_CONFIG_HOME:-$HOME/.config}/autostart/net.vyechi.TerminalLauncher.desktop"
METAINFO="$HOME/.local/share/metainfo/net.vyechi.TerminalLauncher.metainfo.xml"

if [ "${1:-install}" = remove ]; then
  rm -f "$DESK" "$AUTOSTART" "$METAINFO"
  update-desktop-database "$APPS" 2>/dev/null || true
  echo "Removed the menu, start-at-login and metainfo entries (your list in ~/.config/terminal-launcher is kept)."
  exit 0
fi
chmod +x "$HERE/terminal-launcher.py"
mkdir -p "$APPS" "$(dirname "$METAINFO")"
cp "$HERE/assets/net.vyechi.TerminalLauncher.metainfo.xml" "$METAINFO"
# The script's path as one Exec argument and the icon's path, escaped, so a folder with $, %, " or \
# in its name works
{ read -r EXEC_ARG; read -r ICON; } < <(python3 - "$HERE/terminal-launcher.py" "$HERE/assets/terminal-launcher.svg" << 'PY'
import importlib.util, sys
spec = importlib.util.spec_from_file_location("tl", sys.argv[1]); tl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tl)
print(tl.desktop_quote(sys.argv[1]))
print(tl.desktop_string(sys.argv[2]))
PY
)
cat > "$DESK" << DESKTOP
[Desktop Entry]
Type=Application
Name=Terminal Launcher
Comment=Open your saved terminals and coding agents (Claude Code, omp, opencode, Codex CLI, Antigravity CLI)
Exec=python3 $EXEC_ARG
Icon=$ICON
Terminal=false
Categories=Development;Utility;
StartupWMClass=net.vyechi.TerminalLauncher
DESKTOP
if [ -f "$OLD_DESK" ]; then rm -f "$OLD_DESK"; echo "Removed the old Claude Launcher menu entry."; fi
update-desktop-database "$APPS" 2>/dev/null || true
# Rewrite the start-at-login entry so it points at this folder (only if some entry is marked).
python3 - "$HERE/terminal-launcher.py" << 'PY'
import importlib.util, sys
spec = importlib.util.spec_from_file_location("tl", sys.argv[1]); tl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tl)
tl.sync_autostart(tl.load_sessions())
PY
echo "Installed: $DESK"
echo "Find \"Terminal Launcher\" in the app menu (you can pin it to the dock)."
