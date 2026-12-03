#!/bin/bash
# Mac Clean Local installer. Run:  bash install.sh
# Builds the menu-bar app on this Mac (so Gatekeeper doesn't block it) and installs to ~/Applications/MacCleanLocal.
set -euo pipefail

SRC="$(cd "$(dirname "$0")" && pwd)"
DEST="${MAC_CLEAN_DEST:-$HOME/Applications/MacCleanLocal}"

echo "== Mac Clean Local installer"

major="$(sw_vers -productVersion | cut -d. -f1)"
if [ "$major" -lt 15 ]; then
  echo "Needs macOS 15 (Sequoia) or newer. This Mac has $(sw_vers -productVersion)."; exit 1
fi

if ! xcode-select -p >/dev/null 2>&1 || ! [ -x /usr/bin/swiftc ]; then
  echo "Apple Command Line Tools are needed once (free, from Apple)."
  echo "A window will open: click Install, wait for it to finish, then run this script again."
  xcode-select --install || true
  exit 1
fi

# Stop a running copy before replacing it.
pkill -f "MacCleanLocal/Mac Clean Menu.app/Contents/MacOS/MacCleanMenu" 2>/dev/null || true
pkill -f "MacCleanLocal/server.py" 2>/dev/null || true
sleep 1

if [ "$SRC" != "$DEST" ]; then
  mkdir -p "$DEST"
  rsync -a --exclude "Mac Clean Menu.app" --exclude "__pycache__" --exclude ".DS_Store" "$SRC/" "$DEST/"
fi

# Rebuild only when the Swift app itself changed. Every rebuild gets a new ad-hoc signature, and macOS then
# treats it as a brand-new app and asks for every permission (Desktop, Finder, …) all over again.
HASH="$(cat "$DEST/menubar/MacCleanMenu.swift" "$DEST/menubar/build.sh" | shasum -a 256 | cut -d' ' -f1)"
if [ -d "$DEST/Mac Clean Menu.app" ] && [ "$(cat "$DEST/.build_hash" 2>/dev/null)" = "$HASH" ]; then
  echo "== Menu bar app unchanged: kept as is (your macOS permissions stay)"
else
  echo "== Building the menu bar app (takes ~30 seconds)"
  bash "$DEST/menubar/build.sh"
  echo "$HASH" > "$DEST/.build_hash"
fi
chmod +x "$DEST/server.py" "$DEST/Mac Clean.command" "$DEST/uninstall.sh"
xattr -dr com.apple.quarantine "$DEST" 2>/dev/null || true

echo
echo "Installed to: $DEST"
if [ "${MAC_CLEAN_NO_OPEN:-0}" != "1" ]; then
  open "$DEST/Mac Clean Menu.app"
  # MAC_CLEAN_LOGIN_ITEM=yes|no answers the question without a prompt (for scripted / AI-assistant installs).
  yn="${MAC_CLEAN_LOGIN_ITEM:-}"
  if [ -z "$yn" ]; then
    if [ -t 0 ]; then read -r -p "Start Mac Clean automatically when you log in? (y/n) " yn || yn=n; else yn=n; fi
  fi
  case "$yn" in yes|YES|Yes) yn=y ;; esac
  if [ "$yn" = "y" ] || [ "$yn" = "Y" ]; then
    osascript -e "tell application \"System Events\" to make login item at end with properties {path:\"$DEST/Mac Clean Menu.app\", hidden:true}" >/dev/null \
      && echo "Added to Login Items." || echo "Could not add it; add it in System Settings > General > Login Items."
  fi
  echo "Look for the ✦ icon in the menu bar (top right). If macOS asks to access Desktop/Documents/Downloads, click Allow."
fi
