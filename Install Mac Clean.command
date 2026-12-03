#!/bin/bash
# Double-click this file in Finder to install Mac Clean Local. No typing needed.
cd "$(dirname "$0")" || exit 1
clear
echo "Installing Mac Clean Local…"
echo
bash ./install.sh
status=$?
echo
if [ $status -eq 0 ]; then
  echo "Done. Look for the ✦ icon in the menu bar (top right of the screen)."
else
  echo "Install stopped. Read the message above, fix it, then double-click this file again."
fi
echo "You can close this window."
