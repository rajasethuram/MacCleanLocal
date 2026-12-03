# Mac Clean Local

A free Mac cleaner with a web dashboard and a menu-bar widget. It runs only on your Mac, makes no internet
requests, collects no data, and never deletes anything: cleaned files go to the Trash so you can put them back.

Needs macOS 15 (Sequoia) or newer. Pick any one of the three ways below.

## Way 1: Download and double-click (no Terminal, no AI)
1. On this page click the green **Code** button, then **Download ZIP**.
2. Open your **Downloads** folder and double-click `MacCleanLocal-main.zip` to unzip it.
3. Open the `MacCleanLocal-main` folder and double-click **`Install Mac Clean.command`**.
4. macOS will say *"Apple could not verify…"*: click **Done**. Then open **System Settings → Privacy & Security**,
   scroll down, click **Open Anyway** next to "Install Mac Clean.command", and confirm with your Mac password or Touch ID.
   (This appears because the app is free and not sold through Apple. It is asked only once.)
5. A Terminal window opens and installs everything. If a window asks to install **Command Line Tools**,
   click **Install**, wait until it finishes (5–15 min), then double-click `Install Mac Clean.command` again.
6. Answer **y** when asked "Start Mac Clean automatically when you log in?" so it is always in your menu bar.

## Way 2: Ask your AI assistant
Open Claude Code (or another coding assistant) and paste:

> Install Mac Clean Local on my Mac from https://github.com/rajasethuram/MacCleanLocal — follow AGENTS.md in that repo.

It downloads the code, runs the installer and tells you what to click. Steps it follows: [AGENTS.md](AGENTS.md).

## Way 3: One Terminal command
Open **Terminal** (Spotlight: ⌘ Space, type Terminal) and paste:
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

**Update:** repeat the same way you installed. Your settings and history are kept.
**Uninstall:** `bash ~/Applications/MacCleanLocal/uninstall.sh`

**Work / company Mac?** If your IT department blocks apps that are not from the App Store or a known developer,
the "Open Anyway" button may be missing. Ask IT to allow it, or install on a personal Mac.

## What you will see in the menu bar
After installing, an icon appears at the top right of your screen, next to Wi-Fi and the clock:

```
✦ 23%        normal: ✦ is Mac Clean, 23% is your CPU use right now (updates every 3 seconds)
✦ ⚠︎ 57%      warning: your disk is almost full (under 10% free) or memory swap is over 90% full
```
- **Hover** over it to see which problem it is ("disk almost full" or "memory pressure high").
- **Click** it to open the widget: CPU, memory, disk and battery rings, network speed, uptime, swap,
  one recommendation and a **Free Up Space** / **Empty Trash** button.
- With a warning you also get a Mac notification, at most once every 6 hours.
- If you answered **y** to "start at login", it appears by itself every time you turn on your Mac.
  If not: open `~/Applications/MacCleanLocal/Mac Clean Menu.app`, or add it in
  **System Settings → General → Login Items → +**.
- Don't see it? On a MacBook with a notch the menu bar may be full: quit a few other menu-bar apps
  or hold ⌘ and drag icons to make room.

## How to free space (first time)
1. Click the **✦** icon, then **Free Up Space**. The dashboard opens in your browser and runs **Smart Scan**.
2. Look through the list. Items marked **risky** are not ticked by **Select all safe**: leave them unless you know them.
3. Click **Clean**. Ticked items move to the **Trash** (nothing is deleted yet).
4. Use your Mac normally for a day. If something broke, open the Trash, right-click the item, **Put Back**.
5. When all is fine, click **Empty Trash** (in the widget or on the Trash page). Only now is the space freed.

More space: **Space Lens** shows what is big, **Large Files** and **Duplicates** find old copies,
**Uninstaller** removes apps you no longer use. Slow Mac: **Memory Relief** quits heavy apps.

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
- Refuses anything outside your home folder, and anything in: `~/Desktop/work`, `.ssh`, `.aws`, `.kube`, `.gnupg`,
  `.config`, `.claude*`, `Library/Keychains`, `Library/Mail`, `Library/Messages`, iCloud Drive, Photos.
  To protect another folder, add it to the `PROTECTED` list at the top of `server.py`, then run `install.sh` again.
- "Select all safe" skips items marked risky (e.g. Apple caches, Playwright browsers in use).
- Never quits, disables or removes security / IT-management software (VPN, endpoint protection, MDM, remote support).
- Every app it quits is logged in `~/.mac_clean_local/quit_log.json`.

## Privacy
- Listens on `127.0.0.1:8765` only, with a per-run token and Host-header check. Other devices cannot reach it.
- Makes no internet requests. No analytics, no crash reporting, no accounts.
- All data stays in `~/.mac_clean_local/` (history, settings, disk history, quit log).

## Troubleshooting
| Problem | Fix |
|---|---|
| "Apple could not verify…" | System Settings → Privacy & Security → **Open Anyway** (once). |
| No **Open Anyway** button | A company Mac blocks unsigned apps. Ask IT, or use a personal Mac. |
| "Command Line Tools are needed" | Click **Install** in the window that opens, wait, then run the installer again. |
| No ✦ icon in the menu bar | Open `~/Applications/MacCleanLocal/Mac Clean Menu.app`. Menu bar full (notch)? Quit other menu-bar apps. |
| Widget empty or "Server not reachable" | Close and reopen the widget. Still empty: quit with ⏻ and open `Mac Clean Menu.app` again. |
| Scans find nothing in Desktop / Documents / Downloads | You clicked "Don't Allow". System Settings → Privacy & Security → **Files and Folders** → turn on **Mac Clean Menu**. |
| Trash page shows no count | System Settings → Privacy & Security → **Automation** → Mac Clean Menu → turn on **Finder**. |
| Something stopped working after a clean | Open the Trash, right-click the item, **Put Back**. Check **Clean History** for what was moved. |
| Port 8765 already in use | Another program uses it. Quit that program; Mac Clean always uses port 8765. |

## FAQ
- **Does it cost anything or need an account?** No. No sign-up, no Apple Developer account, no subscription.
- **Why does macOS warn "Apple could not verify"?** The app is built on your own Mac and not sold through Apple.
  Removing the warning would need a paid ($99/year) Apple Developer account. It is safe to click **Open Anyway**.
- **Does it send my data anywhere?** No. It never connects to the internet. Read `server.py` to check: it has no
  network code except the local server on `127.0.0.1`.
- **Can it delete my files?** No. It only moves items you tick to the Trash. You decide when to empty the Trash.
- **Does it run all the time?** Only the small menu-bar app and local server (about 50–100 MB of memory together).
  Quit any time with ⏻ in the widget.
- **How do I get updates?** Install again the same way. Settings and history are kept.

## Files
| Path | What |
|---|---|
| `server.py` | Local API server and cleaning logic (Python standard library only) |
| `web/` | Dashboard (`index.html`, `app.js`, `style.css`) and widget (`widget.*`) |
| `menubar/MacCleanMenu.swift`, `menubar/build.sh` | Menu-bar app source; built on your Mac by the installer |
| `install.sh`, `uninstall.sh` | Install / remove |
| `Install Mac Clean.command` | Double-click installer (runs `install.sh`) |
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
