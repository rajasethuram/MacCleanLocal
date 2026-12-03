#!/bin/bash
# One-line installer for Mac Clean Local. Paste this in Terminal:
#   curl -fsSL https://raw.githubusercontent.com/rajasethuram/MacCleanLocal/main/get.sh | bash
# Downloads the latest version, installs it to ~/Applications/MacCleanLocal, starts it, and adds it to Login Items.
set -euo pipefail
URL="https://github.com/rajasethuram/MacCleanLocal/archive/refs/heads/main.tar.gz"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

echo "== Downloading Mac Clean Local…"
curl -fsSL "$URL" | tar -xz -C "$TMP" --strip-components=1

# Start at login unless the person says otherwise (MAC_CLEAN_LOGIN_ITEM=no).
export MAC_CLEAN_LOGIN_ITEM="${MAC_CLEAN_LOGIN_ITEM:-yes}"
bash "$TMP/install.sh" </dev/null

echo
echo "=============================================================="
echo " Mac Clean is installed and running."
echo " Look for the  ✦  icon with a % number at the top right of"
echo " your screen (menu bar). Click it to open Mac Clean."
echo " It starts by itself every time you log in."
echo "=============================================================="
