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

# Apple Command Line Tools give python3 (and swiftc, only needed if no prebuilt app matches). If missing, ask macOS to install them and wait here,
# so the person never has to run the installer twice.
if ! xcode-select -p >/dev/null 2>&1; then
  echo
  echo ">>> Apple Command Line Tools are needed once (free, from Apple)."
  echo ">>> A window is opening now: click  Install  then  Agree.  Leave this window open."
  echo ">>> It takes 5-15 minutes. Installation continues by itself when it finishes."
  xcode-select --install >/dev/null 2>&1 || true
  waited=0
  until xcode-select -p >/dev/null 2>&1 && /usr/bin/python3 -c "import sys" >/dev/null 2>&1; do
    sleep 10; waited=$((waited + 10))
    if [ $((waited % 60)) -eq 0 ]; then echo "    still waiting for Command Line Tools… ($((waited / 60)) min)"; fi
    if [ "$waited" -ge 3600 ]; then
      echo "Command Line Tools did not finish within 1 hour. Install them, then run this again."; exit 1
    fi
  done
  echo ">>> Command Line Tools installed."
fi

# Stop a running copy before replacing it.
pkill -f "$DEST/Mac Clean Menu.app/Contents/MacOS/MacCleanMenu" 2>/dev/null || true
pkill -f "$DEST/server.py" 2>/dev/null || true
for pid in $(lsof -ti tcp:8765 -sTCP:LISTEN 2>/dev/null); do   # also one started as "python3 server.py"
  ps -o command= -p "$pid" | grep -q "server.py" && kill "$pid" 2>/dev/null || true
done
sleep 1

if [ "$SRC" != "$DEST" ]; then
  mkdir -p "$DEST"
  rsync -a --exclude "Mac Clean Menu.app" --exclude "__pycache__" --exclude ".DS_Store" "$SRC/" "$DEST/"
fi

# Menu-bar app. Order: keep the installed one if unchanged > use the prebuilt copy from the repo (no compiler
# needed) > build it here > fall back to an older prebuilt copy. Replacing the app makes macOS ask for its
# permissions again, so it is only replaced when the Swift code changed.
APP="$DEST/Mac Clean Menu.app"
PRE="$DEST/prebuilt/MacCleanMenu.app"
HASH="$(cat "$DEST/menubar/MacCleanMenu.swift" "$DEST/menubar/build.sh" | shasum -a 256 | cut -d' ' -f1)"
if [ -d "$APP" ] && [ "$(cat "$DEST/.build_hash" 2>/dev/null)" = "$HASH" ]; then
  echo "== Menu bar app unchanged: kept as is (your macOS permissions stay)"
elif [ -d "$PRE" ] && [ "$(cat "$DEST/prebuilt/source_hash" 2>/dev/null)" = "$HASH" ]; then
  echo "== Installing the menu bar app"
  rm -rf "$APP"; ditto "$PRE" "$APP"
  echo "$HASH" > "$DEST/.build_hash"
else
  echo "== Building the menu bar app (takes ~30 seconds)"
  if bash "$DEST/menubar/build.sh" >"$DEST/.build_log" 2>&1; then
    echo "$HASH" > "$DEST/.build_hash"
  elif [ -d "$PRE" ]; then
    echo "== Could not build here (Apple's Command Line Tools have a problem); using the ready-made app instead"
    rm -rf "$APP"; ditto "$PRE" "$APP"
    echo "prebuilt" > "$DEST/.build_hash"
  else
    tail -5 "$DEST/.build_log"
    echo "Could not build the menu bar app. Fix Apple's Command Line Tools, then run this again:"
    echo "  sudo rm -rf /Library/Developer/CommandLineTools && xcode-select --install"
    exit 1
  fi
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
