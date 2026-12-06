# Mac Clean Local

A free Mac cleaner with a web dashboard and a menu-bar widget. It runs only on your Mac, collects no data,
makes no internet requests on its own (only the optional speed test and DNS check, when you click them), and never deletes anything: cleaned files go to the Trash so you can put them back.

Needs macOS 15 (Sequoia) or newer.

## Install: copy one line, press Enter (easiest — 2 minutes, nothing else to do)
1. Press **⌘ Space**, type **Terminal**, press **Enter**. A window with text opens.
2. Copy this whole line, paste it into that window (**⌘ V**), press **Enter**:
```bash
curl -fsSL https://raw.githubusercontent.com/rajasethuram/MacCleanLocal/main/get.sh | bash
```
3. Wait. It downloads, installs, starts Mac Clean and sets it to start every time you log in.
   - If a window pops up asking to install **Command Line Tools**: click **Install**, then **Agree**.
     Leave Terminal open; it carries on by itself when that finishes (5–15 minutes, first time only).
4. When it says **"Mac Clean is installed and running"**, look for **✦ 12%** at the top right of your screen. Done.

No "Apple could not verify" warning, no admin password, no account.

## Other ways
**Double-click (no Terminal typing):** on this page click **Code → Download ZIP**, unzip it, and double-click
**`Install Mac Clean.command`**. macOS first says *"Apple could not verify…"*: click **Done**, open
**System Settings → Privacy & Security**, click **Open Anyway**, confirm. (Once only; the one-line way above avoids this.)

**Already downloaded it with VS Code / git clone?** In VS Code: top menu **Terminal → New Terminal**.
In the panel that opens at the bottom, type this and press **Enter**:
```bash
bash install.sh
```
(If VS Code asks *"Do you trust the authors of the files in this folder?"*, click **Yes, I trust the authors**.)
It installs and opens Mac Clean; answer **y** to start at login. Look for **✦** at the top right of your screen.
Later updates: in VS Code click **Source Control → Sync** (or run `git pull`), then `bash install.sh` again.

**Ask your AI assistant:** paste into Claude Code or a similar assistant:
> Install Mac Clean Local on my Mac from https://github.com/rajasethuram/MacCleanLocal — follow AGENTS.md in that repo.

**Update:** run the same one line again. Your settings and history are kept.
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
  one recommendation and a **Free Up Space** / **Delete cleaned items** button.
- With a warning you also get a Mac notification, at most once every 6 hours.
- If you answered **y** to "start at login", it appears by itself every time you turn on your Mac.
  If not: open `~/Applications/MacCleanLocal/Mac Clean Menu.app`, or add it in
  **System Settings → General → Login Items → +**.
- Don't see it? On a MacBook with a notch the menu bar may be full: quit a few other menu-bar apps
  or hold ⌘ and drag icons to make room.

## How to free space (first time)
1. Click the **✦** icon, then **Free Up Space**. The dashboard opens in your browser and runs **Quick Scan**.
2. Look through the list. Items marked **risky** are not ticked by **Select all safe**: leave them unless you know them.
3. Click **Clean**. Ticked items move to the **Trash** (nothing is deleted yet).
4. Use your Mac normally for a day. If something broke, open **Clean History** and click **Put back**.
5. When all is fine, click **Delete cleaned items** (widget) or **Delete Mac Clean's items** (Trash page).
   Only now is the space freed. Only what Mac Clean moved is deleted: other things in your Trash stay.

More space: **Disk Map** shows what is big, **Large Files** and **Duplicates** find old copies,
**Uninstaller** removes apps you no longer use. Slow Mac: **Free Memory** quits heavy apps.

## Permission prompts (each asked once, only when you first use that feature)
| Feature | macOS asks for |
|---|---|
| Quick Scan, Large Files, Duplicates | Desktop / Documents / Downloads folders |
| Trash page | Control Finder (to count and empty the Trash) |
| Startup Items | Control System Events (to list login items) |
| Uninstaller | Data from other apps, App Management |
| Uninstalling a system-owned app | Your admin password (each time) |

Nothing is asked when the app starts.

## What it does
**Menu-bar widget:** live CPU / memory / disk / battery gauges, network speed, uptime, swap, one recommendation,
**Free Up Space** (or **Delete cleaned items** when cleaned files are waiting), Open Mac Clean, Quit.
Shows ⚠︎ and a Mac notification (at most every 6 hours) when the disk is under 10% free or swap is over 90% full.

**Dashboard pages:**
- **Dashboard:** live gauges, recommendations, top processes, 30-day free-space chart.
- **Quick Scan:** all safe categories at once.
- **User Caches, Logs, Developer Caches:** includes Playwright browser versions that no installed Playwright uses,
  the npx cache, old Gradle downloads and conda package caches (the last three are never pre-selected).
- **Trash:** item count, **Delete Mac Clean's items** (only what it moved) or **Empty entire Trash** (everything, asks first).
- **Hidden Space:** big things most cleaners miss: iPhone/iPad backups, Xcode device files and simulators,
  Android emulators, the Docker disk image. Nothing pre-selected; each shows what it is and how old it is.
- **Speed Up:** restart advice (with a Restart button), apps busy in the background with a **Quit** button
  ("Quit · frees ~3 GB"), browser tab count, **Quick wins** (is Chrome/Brave Memory Saver or Edge Sleeping tabs on,
  reduce transparency/motion, heat slow-down, Low Power Mode), **Hidden background helpers** (updaters and helper
  tools from Google, Microsoft, Adobe, Zoom… with what each uses; turn off your own, system-wide ones via
  **Allow in the Background**), command-line tools (claude, node, python… added up), and Spotlight: project folders
  full of generated files (node_modules, .venv) to exclude from indexing.
- **Network:** Wi-Fi band, channel, link speed and signal with advice (for example "you're on slow 2.4 GHz"),
  a 7-day Wi-Fi signal chart (finds weak spots), data use per app right now, your connections in order, saved Wi-Fi
  networks (forget old ones, asks for your admin password), an optional speed test and an optional **DNS check**
  (your DNS vs Cloudflare 1.1.1.1 and Google 8.8.8.8; on a company network it tells you to keep the company DNS).
- **Free Memory:** quit heavy apps. Terminals, editors, Claude and security/IT tools are locked.
- **Battery & Health:** battery capacity vs new, cycle count, condition, temperature; heat slow-down and Low Power Mode; disk health (SMART);
  Time Machine snapshots on this Mac; apps using the most energy right now.
- **Startup Items:** login items and launch agents with the memory and CPU each uses now, heaviest first (turn off or remove).
- **Uninstaller:** removes an app plus its leftovers. Sort by **Least used first**; apps not opened for
  6+ months are tagged.
- **Disk Map:** treemap of what uses your disk, plus **Space Disk Map can't show**: purgeable space, Time Machine
  local snapshots (remove them, asks first) and Microsoft Office/Outlook data (how to shrink it safely inside Outlook;
  never trash that folder).
- **Old Downloads:** files you have not opened for a while (default 60 days), longest unused first, each showing
  "Last opened 8 months ago" or "Never opened", plus when it was downloaded.
- **Large Files, Duplicates (SHA-256), Old Project Envs.**
- **Clean History:** everything Mac Clean moved, with a **Put back** button per item or per clean
  (works until the Trash is emptied).
- **Auto-clean & Alerts:** scheduled safe cleaning (off by default) and smart alerts (on by default, each can be
  turned off): an app using over 80% CPU for 5+ minutes or over a quarter of your memory, a restart reminder
  after 7+ days with high swap, and a **weekly health check**: a health score out of 100 (also on the Dashboard),
  GB safe to clean (it scans, never cleans) and space freed. Company security tools are never named.

## Safety
- Never deletes: items go to the Trash with `/usr/bin/trash`. Space is freed only when you empty the Trash.
- Only acts on items its own scan found. The page sends ids, never paths.
- Refuses anything outside your home folder, and anything in: `~/Desktop/work`, `.ssh`, `.aws`, `.kube`, `.gnupg`,
  `.config`, `.claude*`, any file or folder with "claude" or "anthropic" in its path (AI tool data), `Library/Keychains`, `Library/Mail`, `Library/Messages`, iCloud Drive, Photos.
  To protect another folder, add it to the `PROTECTED` list at the top of `server.py`, then run `install.sh` again.
- "Select all safe" skips items marked risky (e.g. Apple caches, Playwright browsers in use).
- Never quits, disables or removes security / IT-management software (VPN, endpoint protection, MDM, remote support).
- Every app it quits is logged in `~/.mac_clean_local/quit_log.json`.
- **Put back** and **Delete Mac Clean's items** use the exact name each item got in the Trash and check it is still the
  same file, so nothing you trashed yourself is ever moved or deleted.
- Uninstalling a system-owned app: if the app can't be moved to the Trash after your password, its original owners are put back.
- `~/.mac_clean_local/` and its files are readable only by you (folder 700, files 600).

## Privacy
- Listens on `127.0.0.1:8765` only, with a per-run token and Host-header check. Other devices cannot reach it.
- Makes no internet requests on its own. Two exceptions, both only when you click them on the Network page:
  **Run speed test** (Apple's built-in `networkQuality` talks to Apple's servers) and **Check DNS** (asks your DNS,
  1.1.1.1 and 8.8.8.8 for the addresses of 6 common sites such as apple.com). No analytics, no crash reporting, no accounts.
- All data stays in `~/.mac_clean_local/` (history, settings, disk history, Wi-Fi signal log, quit log).

## Troubleshooting
| Problem | Fix |
|---|---|
| "Apple could not verify…" | System Settings → Privacy & Security → **Open Anyway** (once). |
| No **Open Anyway** button | A company Mac blocks unsigned apps. Ask IT, or use a personal Mac. |
| "this SDK is not supported by the compiler" / "redefinition of module SwiftBridging" | Old installer version. Run the one-line install again: it now uses the ready-made app and skips the compiler. |
| "Command Line Tools are needed" | Click **Install** and **Agree** in the window that opens. Keep Terminal open: the install continues by itself. |
| No ✦ icon in the menu bar | Open `~/Applications/MacCleanLocal/Mac Clean Menu.app`. Menu bar full (notch)? Quit other menu-bar apps. |
| Widget empty or "Server not reachable" | Close and reopen the widget. Still empty: quit with ⏻ and open `Mac Clean Menu.app` again. |
| Scans find nothing in Desktop / Documents / Downloads | You clicked "Don't Allow". System Settings → Privacy & Security → **Files and Folders** → turn on **Mac Clean Menu**. |
| Trash page shows no count | System Settings → Privacy & Security → **Automation** → Mac Clean Menu → turn on **Finder**. |
| Something stopped working after a clean | **Clean History** → **Put back** next to the item (before you empty the Trash). |
| Hidden Space says iPhone backups are hidden | Optional: System Settings → Privacy & Security → **Full Disk Access** → turn on Mac Clean Menu. |
| Port 8765 already in use | Another program uses it. Quit that program; Mac Clean always uses port 8765. |

## FAQ
- **Does it cost anything or need an account?** No. No sign-up, no Apple Developer account, no subscription.
- **Why does macOS warn "Apple could not verify"?** The app is built on your own Mac and not sold through Apple.
  Removing the warning would need a paid ($99/year) Apple Developer account. It is safe to click **Open Anyway**.
- **Does it send my data anywhere?** No. It never sends your data anywhere. Read `server.py` to check: it has no
  network code except the local server on `127.0.0.1`. The optional speed test (only when you click it) uses Apple's
  own `networkQuality` tool, which measures speed against Apple's servers; the optional DNS check uses macOS's `dig`.
- **Can it delete my files?** No. It only moves items you tick to the Trash. You decide when to empty the Trash.
- **Does it run all the time?** Only the small menu-bar app and local server (about 50–100 MB of memory together).
  Quit any time with ⏻ in the widget.
- **How do I get updates?** Run the one-line install again. Settings and history are kept.
- **What if Mac Clean stops?** The ✦ icon restarts its server by itself within a few seconds.

## Files
| Path | What |
|---|---|
| `server.py` | Local API server and cleaning logic (Python standard library only) |
| `web/` | Dashboard (`index.html`, `app.js`, `style.css`) and widget (`widget.*`) |
| `menubar/MacCleanMenu.swift`, `menubar/build.sh` | Menu-bar app source |
| `prebuilt/MacCleanMenu.app` | Ready-made menu-bar app (universal) that the installer copies; rebuild with `menubar/make_prebuilt.sh` |
| `install.sh`, `uninstall.sh` | Install / remove |
| `get.sh` | One-line installer: downloads the latest version and runs `install.sh` |
| `Install Mac Clean.command` | Double-click installer (runs `install.sh`) |
| `Mac Clean.command` | Start the server without the menu-bar app (double-click) |
| `AGENTS.md` | Install steps for AI assistants |

Installer options (environment variables): `MAC_CLEAN_DEST` (install folder), `MAC_CLEAN_LOGIN_ITEM=yes|no`
(answer the login question), `MAC_CLEAN_NO_OPEN=1` (do not open the app).

## API
All requests need the `X-Token` header from the page.
- `GET /api/stats`, `/api/scan?cat=<caches|logs|dev|hidden|envs|downloads|large|dups>[&start=1]`, `/api/history`,
  `/api/trash[?count=1]`, `/api/health`, `/api/apps/memory`, `/api/apps/installed`, `/api/apps/leftovers`, `/api/startup`,
  `/api/lens`, `/api/disk-history`, `/api/settings`
- `POST /api/clean {"ids": [...]}`, `/api/reveal`, `/api/trash/open`, `/api/trash/empty {"confirm": true}`,
  `/api/restore {"time": ..., "path": optional}`, `/api/apps/quit`, `/api/startup/toggle`, `/api/startup/remove-login`, `/api/settings`, `/api/autoclean/run`
