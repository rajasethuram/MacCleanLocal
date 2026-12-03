#!/bin/bash
# Removes Mac Clean Local. Run:  bash ~/Applications/MacCleanLocal/uninstall.sh
set -u
DEST="${MAC_CLEAN_DEST:-$HOME/Applications/MacCleanLocal}"
pkill -f "Mac Clean Menu.app/Contents/MacOS/MacCleanMenu" 2>/dev/null
pkill -f "MacCleanLocal/server.py" 2>/dev/null
osascript -e 'tell application "System Events" to delete (every login item whose name is "Mac Clean Menu")' >/dev/null 2>&1
rm -rf "$DEST" "$HOME/.mac_clean_local"
echo "Mac Clean Local removed. (Files it moved to the Trash are still in the Trash.)"
