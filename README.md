# Mac Clean Local

A free Mac cleaner with a web dashboard and a menu-bar widget. It runs only on your Mac, makes no internet
requests, collects no data, and never deletes anything: cleaned files go to the Trash so you can put them back.

## Install with your AI assistant (easiest)
Open Claude Code (or another coding assistant) and paste:

> Install Mac Clean Local on my Mac from https://github.com/rajasethuram/MacCleanLocal — follow AGENTS.md in that repo.

It downloads the code, runs the installer and tells you what to click. Steps it follows: [AGENTS.md](AGENTS.md).

## Install yourself (macOS 15 Sequoia or newer)
Open **Terminal** and paste:
```bash
mkdir -p ~/Downloads/MacCleanLocal-src
curl -fsSL https://github.com/rajasethuram/MacCleanLocal/archive/refs/heads/main.tar.gz \
  | tar -xz -C ~/Downloads/MacCleanLocal-src --strip-components=1
bash ~/Downloads/MacCleanLocal-src/install.sh
```
- If a window asks to install **Command Line Tools**, click **Install**, wait until it finishes, then run the last line again.
- It installs to `~/Applications/MacCleanLocal` and asks if it should start when you log in.
- Look for the **✦** icon with a CPU % in the menu bar (top right).
- No admin password, Homebrew, pip or Node needed. Uses the Python and Swift that come with Apple's Command Line Tools.

**Update:** run the same commands again. Your settings and history are kept.
**Uninstall:** `bash ~/Applications/MacCleanLocal/uninstall.sh`

## Permission prompts (each asked once, only when you first use that feature)
| Feature | macOS asks for |
|---|---|
| Smart Scan, Large Files, Duplicates | Desktop / Documents / Downloads folders |
| Trash page | Control Finder (to count and empty the Trash) |
| Startup Items | Control System Events (to list login items) |
| Uninstaller | Data from other apps, App Management |
| Uninstalling a system-owned app | Your admin password (each time) |

Nothing is asked when the app starts.

## What it does
**Menu-bar widget:** live CPU / memory / disk / battery gauges, network speed, uptime, swap, one recommendation,
**Free Up Space** (or **Empty Trash** when cleaned files are waiting), Open Mac Clean, Quit.
Shows ⚠︎ and a Mac notification (at most every 6 hours) when the disk is under 10% free or swap is over 90% full.

**Dashboard pages:**
- **Dashboard:** live gauges, recommendations, top processes, 30-day free-space chart.
- **Smart Scan:** all safe categories at once.
- **User Caches, Logs, Developer Caches:** includes Playwright browser versions that no installed Playwright uses.
- **Trash:** item count and Empty Trash (two clicks, as it is permanent).
- **Memory Relief:** quit heavy apps. Terminals, editors, Claude and security/IT tools are locked.
- **Startup Items:** login items and launch agents (turn off or remove).
- **Uninstaller:** removes an app plus its leftovers.
- **Space Lens:** treemap of what uses your disk.
- **Large Files, Duplicates (SHA-256), Old Downloads, Old Project Envs.**
- **Clean History, Auto-clean & Alerts:** scheduled safe cleaning (off by default).

## Safety
- Never deletes: items go to the Trash with `/usr/bin/trash`. Space is freed only when you empty the Trash.
- Only acts on items its own scan found. The page sends ids, never paths.
- Refuses anything outside your home folder, and anything in: `.ssh`, `.aws`, `.kube`, `.gnupg`, `.config`, `.claude*`,
  `Library/Keychains`, `Library/Mail`, `Library/Messages`, iCloud Drive, Photos.
- "Select all safe" skips items marked risky (e.g. Apple caches, Playwright browsers in use).
- Never quits, disables or removes security / IT-management software (VPN, endpoint protection, MDM, remote support).
- Every app it quits is logged in `~/.mac_clean_local/quit_log.json`.

## Privacy
- Listens on `127.0.0.1:8765` only, with a per-run token and Host-header check. Other devices cannot reach it.
- Makes no internet requests. No analytics, no crash reporting, no accounts.
- All data stays in `~/.mac_clean_local/` (history, settings, disk history, quit log).

## Files
| Path | What |
|---|---|
| `server.py` | Local API server and cleaning logic (Python standard library only) |
| `web/` | Dashboard (`index.html`, `app.js`, `style.css`) and widget (`widget.*`) |
| `menubar/MacCleanMenu.swift`, `menubar/build.sh` | Menu-bar app source; built on your Mac by the installer |
| `install.sh`, `uninstall.sh` | Install / remove |
| `Mac Clean.command` | Start the server without the menu-bar app (double-click) |
| `AGENTS.md` | Install steps for AI assistants |

Installer options (environment variables): `MAC_CLEAN_DEST` (install folder), `MAC_CLEAN_LOGIN_ITEM=yes|no`
(answer the login question), `MAC_CLEAN_NO_OPEN=1` (do not open the app).

## API
All requests need the `X-Token` header from the page.
- `GET /api/stats`, `/api/scan?cat=<caches|logs|dev|envs|downloads|large|dups>[&start=1]`, `/api/history`,
  `/api/trash[?count=1]`, `/api/apps/memory`, `/api/apps/installed`, `/api/apps/leftovers`, `/api/startup`,
  `/api/lens`, `/api/disk-history`, `/api/settings`
- `POST /api/clean {"ids": [...]}`, `/api/reveal`, `/api/trash/open`, `/api/trash/empty {"confirm": true}`,
  `/api/apps/quit`, `/api/startup/toggle`, `/api/startup/remove-login`, `/api/settings`, `/api/autoclean/run`
