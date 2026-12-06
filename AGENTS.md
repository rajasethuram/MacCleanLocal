# Instructions for AI assistants (Claude Code, Codex, Cursor, …)

A person gave you this repository's URL and asked you to install Mac Clean Local on their Mac.
Follow these steps exactly. Do not change any code. Do not run anything else from this repository.

## What it is
A local Mac cleaner: Python standard-library server on `127.0.0.1:8765` + web UI + a Swift menu-bar widget.
It makes no internet requests on its own (only an optional speed test and DNS check the person clicks), collects no data, and never deletes files (it moves them to the Trash).

## Requirements
- macOS 15 (Sequoia) or newer: check with `sw_vers -productVersion`.
- Apple Command Line Tools (provides `/usr/bin/python3`; the menu-bar app is prebuilt, no compiler needed): check with `xcode-select -p`.
  If missing, the installer opens Apple's install window itself and waits: **tell the person to click
  Install and Agree** (5–15 minutes). You cannot click it for them.
- No pip packages, no Homebrew, no Node, no admin password needed to install.

## Install
```bash
curl -fsSL https://raw.githubusercontent.com/rajasethuram/MacCleanLocal/main/get.sh | bash
```
- Set `MAC_CLEAN_LOGIN_ITEM=no` before `bash` (`… | MAC_CLEAN_LOGIN_ITEM=no bash`) if the person does not
  want it to start at login. Default: starts at login.
- It downloads the latest version to a temporary folder, installs to `~/Applications/MacCleanLocal`,
  copies the ready-made menu-bar app and opens it.
- If Command Line Tools are missing it opens Apple's install window and **waits** (up to 1 hour). Tell the
  person to click Install and Agree. Run the command with a long timeout, or in the background, and wait.

## Verify
```bash
lsof -ti tcp:8765 -sTCP:LISTEN && echo "server running"
pgrep -f "Mac Clean Menu.app" && echo "menu-bar app running"
```
Then tell the person: look for the ✦ icon with a CPU % in the menu bar (top right). Click it for the widget;
"Open Mac Clean" opens the full dashboard at http://127.0.0.1:8765.

## Tell the person about macOS permission prompts (normal, each asked once)
Nothing is asked at launch. macOS asks only the first time a feature needs it:
1. Desktop, Documents, Downloads folders: on first Quick Scan / Large Files / Duplicates. Click Allow.
2. "Control Finder": on the Trash page (to count/empty the Trash).
3. "Control System Events": on Startup Items (to list login items).
4. "Access data from other apps" and "App Management": on the Uninstaller.
5. Admin password: only when uninstalling an app owned by the system (e.g. installed by a .pkg).

## Update to the newest version
Run the Install command again. Settings and history in `~/.mac_clean_local/` are kept.
macOS permissions are kept unless the menu-bar app's Swift code changed.

## Uninstall
```bash
bash ~/Applications/MacCleanLocal/uninstall.sh
```

## Troubleshooting
- Widget empty / "Server not reachable": `pkill -f MacCleanLocal/server.py; open ~/Applications/MacCleanLocal/"Mac Clean Menu.app"`.
- Port 8765 in use by something else: stop that program; Mac Clean always uses 8765.
- "App can't be opened" from Gatekeeper: `xattr -dr com.apple.quarantine ~/Applications/MacCleanLocal` and reopen.
