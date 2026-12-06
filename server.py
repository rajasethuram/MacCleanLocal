#!/usr/bin/env python3
"""Mac Clean Local: a small Mac cleaner with a web UI that runs only on this Mac.

Privacy and safety:
  * The server listens on 127.0.0.1 only and makes no internet requests on its own
    (only the speed test and the DNS check, when you click them, contact servers on the internet).
  * Every API call needs a per-run token and a localhost Host header, so other
    websites open in your browser cannot drive it.
  * "Clean" never deletes. It moves items to the macOS Trash with /usr/bin/trash.
    The only permanent action is "Empty Trash", which always asks first.
  * The server only acts on items its own scans found (the browser sends ids,
    not paths), and protected folders are refused again at clean time.
  * Company security / IT tools are never offered for removal or disabling.

Run:  python3 server.py          (opens http://127.0.0.1:8765 in your browser)
Uses only the Python standard library (works on the macOS system Python 3.9).
"""
import ctypes
import glob
import hashlib
import datetime
import json
import os
import plistlib
import re
import secrets
import shlex
import shutil
import subprocess
import threading
import time
import uuid
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

HOME = Path.home()
PORT = int(os.environ.get("MAC_CLEAN_PORT", "8765"))
APP_DIR = Path(__file__).resolve().parent
WEB_DIR = APP_DIR / "web"
DATA_DIR = HOME / ".mac_clean_local"
HISTORY_FILE = DATA_DIR / "history.json"
SETTINGS_FILE = DATA_DIR / "settings.json"
DISK_HISTORY_FILE = DATA_DIR / "disk_history.json"
TOKEN = secrets.token_urlsafe(24)
TRASH_BIN = "/usr/bin/trash"
UID = os.getuid()

# Never touched, nor anything inside them, nor any folder that contains them.
PROTECTED = [
    HOME / "Desktop" / "work",
    HOME / ".ssh", HOME / ".aws", HOME / ".kube", HOME / ".gnupg", HOME / ".config",
    HOME / ".claude", HOME / ".claude-personal", HOME / ".claude-office",
    HOME / "Library" / "Keychains", HOME / "Library" / "Mail",
    HOME / "Library" / "Messages", HOME / "Library" / "Mobile Documents",
    HOME / "Library" / "Photos", HOME / "Pictures" / "Photos Library.photoslibrary",
    DATA_DIR, APP_DIR,
]
# Folders that may be scanned inside but never removed themselves.
NEVER_REMOVE_ITSELF = {
    HOME, HOME / "Desktop", HOME / "Documents", HOME / "Downloads", HOME / "Library",
    HOME / "Library" / "Caches", HOME / "Library" / "Logs", HOME / "Library" / "Developer",
    HOME / "Library" / "Application Support", HOME / "Library" / "Preferences",
    HOME / "Library" / "Containers", HOME / "Library" / "Group Containers",
    HOME / "Pictures", HOME / "Movies", HOME / "Music", HOME / ".cache", HOME / ".npm",
    HOME / "Applications",
}
APP_FOLDERS = [Path("/Applications"), HOME / "Applications"]

# Company security / device-management / remote-support tools: shown, never removed or disabled.
SECURITY_WORDS = (
    "sentinel", "cososys", "endpoint protector", "eppclient", "epp.", "crowdstrike", "falcon", "instasafe",
    "zscaler", "jamf", "kandji", "company portal", "intune", "forti", "globalprotect", "paloalto",
    "netskope", "cisco", "sophos", "defender", "carbonblack", "carbon black", "mosyle", "addigy",
    "okta", "anydesk", "philandro", "tanium", "trendmicro", "mcafee", "symantec", "cylance",
)

# Caches that are safe to remove but costly to rebuild: listed, never pre-selected or auto-cleaned.
CACHE_NOTES = {
    "ms-playwright-go": "Playwright (Go) browsers",
    "Cypress": "Cypress binary (re-downloads on next run)",
    "JetBrains": "JetBrains IDE indexes",
}


def is_security(text):
    t = (text or "").lower()
    return any(w in t for w in SECURITY_WORDS)


# ---------------------------------------------------------------- safety ---

def _norm(p):
    """Absolute path with the parent's symlinks resolved, the leaf itself kept."""
    p = Path(os.path.abspath(p))
    return Path(os.path.realpath(p.parent)) / p.name


def _bundle_id(app_path):
    try:
        with open(Path(app_path) / "Contents" / "Info.plist", "rb") as f:
            return plistlib.load(f).get("CFBundleIdentifier", "") or ""
    except Exception:
        return ""


def _is_ai_tool_data(p):
    """Claude / Anthropic files (CLI caches, desktop app data, settings): never offered, never touched."""
    if HOME not in p.parents:
        return False
    return any("claude" in x.lower() or "anthropic" in x.lower() for x in p.relative_to(HOME).parts)


def is_protected(path):
    p = _norm(path)
    # Uninstaller: a top-level app bundle in /Applications (not Apple's, not security tools).
    if p.suffix == ".app" and p.parent == Path("/Applications"):
        bid = _bundle_id(p)
        return bid.startswith("com.apple.") or is_security(p.name + " " + bid)
    if p in NEVER_REMOVE_ITSELF:
        return True
    if HOME not in p.parents:
        return True  # only ever act inside your home folder
    if _is_ai_tool_data(p):
        return True
    for prot in PROTECTED:
        if p == prot or prot in p.parents or p in prot.parents:
            return True
    if p.suffix == ".app" and is_security(p.name + " " + _bundle_id(p)):
        return True
    return False


def inside_protected(path):
    """True for a protected folder or anything in it (used to prune scans)."""
    p = _norm(path)
    return _is_ai_tool_data(p) or any(p == prot or prot in p.parents for prot in PROTECTED)


# ------------------------------------------------------------- utilities ---

def _run(cmd, timeout=10):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout
    except Exception:
        return ""


def load_json(path, default):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return default


def _private_data_dir():
    """~/.mac_clean_local holds paths of your files: readable by you only (folder 700, files 600)."""
    DATA_DIR.mkdir(mode=0o700, exist_ok=True)
    os.chmod(DATA_DIR, 0o700)


def tighten_data_permissions():
    _private_data_dir()
    for f in DATA_DIR.iterdir():
        try:
            if f.is_file():
                os.chmod(f, 0o600)
        except OSError:
            pass


def save_json(path, data):
    _private_data_dir()
    tmp = Path(str(path) + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(json.dumps(data, indent=1))
    os.chmod(tmp, 0o600)  # in case the .tmp file already existed with wider permissions
    os.replace(tmp, path)


DEFAULT_SETTINGS = {"autoclean": False, "autoclean_days": 7, "last_autoclean": 0, "last_trash_empty": 0,
                    "alert_cpu": True, "alert_restart": True, "alert_weekly": True,
                    "last_weekly": 0, "alert_times": {}}
_settings_lock = threading.Lock()


def load_settings():
    s = dict(DEFAULT_SETTINGS)
    s.update(load_json(SETTINGS_FILE, {}))
    return s


def update_settings(**kw):
    with _settings_lock:
        s = load_settings()
        s.update(kw)
        save_json(SETTINGS_FILE, s)
        return s


def notify(title, text):
    clean = lambda s: re.sub(r'["\\]', "", str(s))[:200]
    _run(["osascript", "-e", f'display notification "{clean(text)}" with title "{clean(title)}"'], timeout=10)


def du_bytes(path):
    out = _run(["du", "-skx", str(path)], timeout=900)
    try:
        return int(out.split()[0]) * 1024
    except (IndexError, ValueError):
        return 0


def _age_days(path):
    try:
        return int((time.time() - Path(path).lstat().st_mtime) / 86400)
    except OSError:
        return None


def _children(folder):
    try:
        return sorted(p for p in Path(folder).iterdir() if p.name not in (".DS_Store", ".localized"))
    except OSError:
        return []


_pool = ThreadPoolExecutor(max_workers=12)
_scan_lock = threading.RLock()
ITEM_INDEX = {}    # item id -> path (only paths found by our own scans)


def register(path):
    item_id = uuid.uuid4().hex[:12]
    with _scan_lock:
        ITEM_INDEX[item_id] = str(path)
    return item_id


# Generic background jobs (Disk Map folders, installed apps).
JOBS = {}


def start_job(key, fn, force=False, max_age=None):
    with _scan_lock:
        j = JOBS.get(key)
        if j and j["status"] == "scanning":
            return
        if j and not force and j["status"] == "done" and (max_age is None or time.time() - j["finished"] < max_age):
            return
        JOBS[key] = {"status": "scanning", "started": time.time()}

    def run():
        try:
            res = fn()
            with _scan_lock:
                JOBS[key] = {"status": "done", "result": res, "finished": time.time()}
        except Exception as e:
            with _scan_lock:
                JOBS[key] = {"status": "error", "error": str(e)}
    threading.Thread(target=run, daemon=True).start()


def job_state(key):
    with _scan_lock:
        return JOBS.get(key, {"status": "idle"})


# ----------------------------------------------------------------- stats ---

class CpuSampler:
    """CPU % from mach host_statistics deltas (same source Activity Monitor uses)."""

    def __init__(self):
        self.prev = None
        self.ok = True
        try:
            self.lib = ctypes.CDLL("/usr/lib/libSystem.dylib")
            self.lib.mach_host_self.restype = ctypes.c_uint
            self.host = self.lib.mach_host_self()
        except OSError:
            self.ok = False

    def _ticks(self):
        arr = (ctypes.c_uint * 4)()
        count = ctypes.c_uint(4)
        if self.lib.host_statistics(self.host, 3, arr, ctypes.byref(count)) != 0:
            return None
        return list(arr)  # user, system, idle, nice

    def percent(self):
        if not self.ok:
            return None
        cur = self._ticks()
        if cur is None:
            return None
        prev, self.prev = self.prev, cur
        if prev is None:
            time.sleep(0.25)
            return self.percent()
        d = [c - p for c, p in zip(cur, prev)]
        total = sum(d)
        return round(100.0 * (total - d[2]) / total, 1) if total else 0.0


CPU = CpuSampler()
_net_prev = {"t": None, "rx": 0, "tx": 0}
_stats_lock = threading.Lock()


def memory_stats():
    total = int(_run(["sysctl", "-n", "hw.memsize"]).strip() or 0)
    vm = _run(["vm_stat"])
    m = re.search(r"page size of (\d+)", vm)
    page = int(m.group(1)) if m else 16384

    def pages(label):
        m = re.search(re.escape(label) + r":\s+(\d+)", vm)
        return int(m.group(1)) if m else 0

    app = pages("Anonymous pages") - pages("Pages purgeable")
    if app <= 0:
        app = pages("Pages active")
    wired = pages("Pages wired down")
    compressed = pages("Pages occupied by compressor")
    used = (app + wired + compressed) * page
    swap = _run(["sysctl", "-n", "vm.swapusage"])
    sw = {}
    for key in ("total", "used"):
        m = re.search(key + r" = ([\d.]+)M", swap)
        sw[key] = float(m.group(1)) * 1024 * 1024 if m else 0
    return {
        "total": total, "used": used,
        "percent": round(100.0 * used / total, 1) if total else None,
        "wired": wired * page, "compressed": compressed * page, "app": app * page,
        "swap_total": sw["total"], "swap_used": sw["used"],
    }


def disk_stats():
    target = "/System/Volumes/Data" if os.path.exists("/System/Volumes/Data") else "/"
    du = shutil.disk_usage(target)
    used = du.total - du.free
    return {"total": du.total, "free": du.free, "used": used,
            "percent": round(100.0 * used / du.total, 1)}


def battery_stats():
    out = _run(["pmset", "-g", "batt"])
    m = re.search(r"(\d+)%;\s*([^;]+);\s*([^\s]+)", out)
    if not m:
        return None
    src = re.search(r"'([^']+)'", out)
    return {"percent": int(m.group(1)), "state": m.group(2).strip(),
            "remaining": m.group(3), "source": src.group(1) if src else ""}


def network_stats():
    rx = tx = 0
    for line in _run(["netstat", "-ib"]).splitlines()[1:]:
        cols = line.split()
        if len(cols) < 10 or not cols[2].startswith("<Link#") or cols[0].startswith(("lo", "gif", "stf", "utun", "awdl", "llw", "anpi", "bridge", "ap")):
            continue
        off = 1 if ":" in cols[3] else 0  # rows without a MAC address have one column fewer
        try:
            rx += int(cols[5 + off])
            tx += int(cols[8 + off])
        except (ValueError, IndexError):
            pass
    now = time.time()
    with _stats_lock:
        prev = dict(_net_prev)
        _net_prev.update(t=now, rx=rx, tx=tx)
    if prev["t"] is None or now <= prev["t"]:
        return {"down": 0, "up": 0}
    dt = now - prev["t"]
    return {"down": max(0, (rx - prev["rx"]) / dt), "up": max(0, (tx - prev["tx"]) / dt)}


def uptime_seconds():
    m = re.search(r"sec = (\d+)", _run(["sysctl", "-n", "kern.boottime"]))
    return int(time.time() - int(m.group(1))) if m else None


def top_processes(n=6):
    rows = []
    for line in _run(["ps", "-Aceo", "pid,pcpu,rss,comm", "-r"]).splitlines()[1:n + 1]:
        parts = line.split(None, 3)
        if len(parts) == 4:
            rows.append({"pid": int(parts[0]), "cpu": float(parts[1]),
                         "mem": int(parts[2]) * 1024, "name": parts[3]})
    return rows


def all_stats():
    with _stats_lock:
        cpu = CPU.percent()
    mem, up = memory_stats(), uptime_seconds()
    return {
        "cpu": cpu, "cores": os.cpu_count(), "memory": mem, "disk": disk_stats(),
        "battery": battery_stats(), "network": network_stats(), "uptime": up,
        "processes": top_processes(), "time": time.time(), "restart": restart_advice(mem, up),
        "score": health_score(mem, up),
    }


# ------------------------------------------------------- running apps -------

def running_apps():
    """Group running processes by their outermost .app bundle (memory per app)."""
    groups = {}
    for line in _run(["ps", "-axo", "pid=,rss=,comm="]).splitlines():
        parts = line.strip().split(None, 2)
        if len(parts) < 3:
            continue
        _pid, rss, comm = parts
        i = comm.find(".app/")
        if i < 0:
            continue
        bundle = comm[:i + 4]
        if bundle.startswith(("/System/", "/usr/", "/Library/Apple/")):
            continue
        g = groups.setdefault(bundle, {"bundle": bundle, "mem": 0, "procs": 0})
        try:
            g["mem"] += int(rss) * 1024
        except ValueError:
            pass
        g["procs"] += 1
    out = []
    for g in groups.values():
        g["name"] = Path(g["bundle"]).stem
        g["bundle_id"] = _bundle_id(g["bundle"])
        out.append(g)
    return out


QUIT_INDEX = {}


# Quitting these closes every terminal / shell inside them (and anything running there, like Claude Code).
TERMINAL_APPS = {
    "com.cmuxterm.app", "dev.warp.warp-stable", "com.apple.terminal", "com.googlecode.iterm2",
    "com.mitchellh.ghostty", "net.kovidgoyal.kitty", "org.alacritty", "io.alacritty", "co.zeit.hyper",
    "com.microsoft.vscode", "com.todesktop.230313mzl4w4u92", "com.jetbrains.pycharm", "com.jetbrains.pycharm.ce",
    "com.anthropic.claudefordesktop",
}
QUIT_LOG = DATA_DIR / "quit_log.json"


def _is_terminal(name, bid):
    t = (name + " " + bid).lower()
    return bid.lower() in TERMINAL_APPS or any(
        w in t for w in ("cmux", "claude", "terminal", "iterm", "warp", "ghostty", "kitty", "alacritty"))


def app_memory():
    # Hide Mac Clean itself and Python (runs Mac Clean's server and your scripts, not an app to quit).
    apps = [a for a in running_apps() if a["bundle_id"] != "local.macclean.menu"
            and not a["bundle_id"].startswith("org.python.") and a["name"] != "Python"]
    apps.sort(key=lambda a: a["mem"], reverse=True)
    apps = apps[:20]
    for a in apps:
        a["id"] = uuid.uuid4().hex[:12]
        a["security"] = is_security(a["name"] + " " + a["bundle_id"])
        a["terminal"] = _is_terminal(a["name"], a["bundle_id"])
        QUIT_INDEX[a["id"]] = a
    return apps


def quit_app(app_id):
    a = QUIT_INDEX.get(app_id)
    if not a:
        return {"ok": False, "error": "Unknown app, refresh the list"}
    if a.get("security"):
        return {"ok": False, "error": "Company security tool, not quit"}
    if a.get("terminal"):
        return {"ok": False, "error": "Terminal / editor app: quitting it closes all your terminals. Quit it yourself if you really mean to."}
    log = load_json(QUIT_LOG, [])
    log.append({"time": time.time(), "name": a["name"], "bundle_id": a["bundle_id"], "mem": a["mem"]})
    save_json(QUIT_LOG, log[-200:])
    bid, name = a["bundle_id"], a["name"]
    if bid and re.fullmatch(r"[A-Za-z0-9.\-_]+", bid):
        target = f'application id "{bid}"'
    elif re.fullmatch(r"[A-Za-z0-9 .\-_()]+", name):
        target = f'application "{name}"'
    else:
        return {"ok": False, "error": "Unusual app name, quit it yourself"}
    r = subprocess.run(["osascript", "-e", f"tell {target} to quit"], capture_output=True, text=True, timeout=30)
    time.sleep(1.5)
    still = any(x["bundle"] == a["bundle"] for x in running_apps())
    return {"ok": r.returncode == 0 and not still, "still_running": still,
            "error": (r.stderr.strip()[:200] if r.returncode else ("App asked to stay open (unsaved work?)" if still else ""))}


# ------------------------------------------------------------------ scan ---

def _item(path, note="", selected=True, extra=None, risky=False):
    d = {"path": str(path), "name": Path(path).name, "note": note, "selected": selected, "risky": risky}
    if extra:
        d.update(extra)
    return d


def scan_caches(_params):
    items = []
    for p in _children(HOME / "Library" / "Caches"):
        if p.name == "ms-playwright":
            continue  # handled smartly under Developer Caches
        if p.name in CACHE_NOTES:
            items.append(_item(p, CACHE_NOTES[p.name], selected=False, risky=True))
        elif p.name.startswith("com.apple."):
            items.append(_item(p, "Apple cache: macOS rebuilds it; some are locked by the system", selected=False, risky=True))
        else:
            items.append(_item(p, "App cache, rebuilt automatically (quit the app first)"))
    return items


def scan_logs(_params):
    return [_item(p, "Log files") for p in _children(HOME / "Library" / "Logs")]


def _site_packages_browsers(venv):
    return glob.glob(str(venv / "lib" / "python*" / "site-packages" / "playwright" / "driver" / "package" / "browsers.json"))


def playwright_in_use():
    """Browser folders (e.g. chromium-1208) that some installed Playwright still needs."""
    files = set()
    roots = [HOME / "Desktop", HOME / "Documents", HOME / "Projects", HOME / "Developer", HOME / "code", HOME / "Downloads"]
    deadline = time.time() + 40
    for root in roots:
        if not root.is_dir():
            continue
        base = len(root.parts)
        for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
            if time.time() > deadline:
                break
            d = Path(dirpath)
            if "pyvenv.cfg" in filenames:
                files.update(_site_packages_browsers(d))
                dirnames[:] = []
                continue
            if d.name == "node_modules":
                files.update(glob.glob(str(d / "playwright-core" / "browsers.json")))
                files.update(glob.glob(str(d / ".pnpm" / "playwright-core@*" / "node_modules" / "playwright-core" / "browsers.json")))
                dirnames[:] = []
                continue
            dirnames[:] = [n for n in dirnames if n not in (".git", "Library", ".Trash") and
                           (n == "node_modules" or not n.startswith(".") or n in (".venv", ".env"))
                           and len(d.parts) - base < 7]
    patterns = [
        HOME / "Library/Python/*/lib/python/site-packages/playwright/driver/package/browsers.json",
        "/opt/homebrew/lib/python3*/site-packages/playwright/driver/package/browsers.json",
        "/usr/local/lib/python3*/site-packages/playwright/driver/package/browsers.json",
        "/Library/Frameworks/Python.framework/Versions/*/lib/python*/site-packages/playwright/driver/package/browsers.json",
        HOME / ".pyenv/versions/*/lib/python*/site-packages/playwright/driver/package/browsers.json",
        HOME / "*conda*/lib/python*/site-packages/playwright/driver/package/browsers.json",
        HOME / "opt/*conda*/lib/python*/site-packages/playwright/driver/package/browsers.json",
        HOME / ".npm/_npx/*/node_modules/playwright-core/browsers.json",
        "/opt/homebrew/lib/node_modules/*/node_modules/playwright-core/browsers.json",
        "/opt/homebrew/lib/node_modules/playwright-core/browsers.json",
        "/usr/local/lib/node_modules/*/node_modules/playwright-core/browsers.json",
    ]
    for pat in patterns:
        files.update(glob.glob(str(pat)))
    used = set()
    for f in files:
        try:
            data = json.loads(Path(f).read_text())
        except (OSError, ValueError):
            continue
        for b in data.get("browsers", []):
            if b.get("name") and b.get("revision"):
                used.add(f'{b["name"].replace("-", "_")}-{b["revision"]}')
    return used, len(files)


def scan_dev(_params):
    c = []
    as_ = HOME / "Library" / "Application Support"
    known = [
        (HOME / ".npm" / "_cacache", "npm download cache", True, False),
        (HOME / ".npm" / "_logs", "npm logs", True, False),
        (HOME / ".npm" / "_npx", "npx tool cache (tools re-download on next run, including npx-based MCP servers)", False, True),
        (HOME / ".gradle" / "daemon", "Gradle daemon logs", True, False),
        (HOME / "Library" / "Caches" / "pip", "pip download cache", True, False),
        (HOME / ".cache" / "pip", "pip download cache", True, False),
        (HOME / "Library" / "pnpm" / "store", "pnpm store", True, False),
        (HOME / ".yarn" / "berry" / "cache", "Yarn cache", True, False),
        (HOME / "Library" / "Caches" / "Homebrew", "Homebrew downloads (same as `brew cleanup`)", True, False),
        (HOME / "Library" / "Developer" / "Xcode" / "DerivedData", "Xcode build data", True, False),
        (HOME / "Library" / "Developer" / "CoreSimulator" / "Caches", "Simulator caches", True, False),
        (HOME / "Library" / "Developer" / "Xcode" / "Archives", "Xcode archives (keep if you ship builds)", False, True),
        (HOME / ".m2" / "repository", "Maven jars (re-download on next build)", False, True),
        (HOME / ".gradle" / "caches", "Gradle caches (re-download on next build)", False, True),
        (as_ / "Code" / "Cache", "VS Code cache", True, False),
        (as_ / "Code" / "CachedData", "VS Code cached data", True, False),
        (as_ / "Code" / "CachedExtensionVSIXs", "VS Code extension installers", True, False),
        (as_ / "Cursor" / "Cache", "Cursor cache", True, False),
        (as_ / "Cursor" / "CachedData", "Cursor cached data", True, False),
    ]
    seen = set()
    for path, note, sel, risky in known:
        if path.exists() and str(path) not in seen:
            seen.add(str(path))
            c.append(_item(path, note, sel, risky=risky))
    for p in _children(HOME / ".gradle" / "wrapper" / "dists"):
        if p.is_dir():
            c.append(_item(p, f"Gradle {p.name.replace('gradle-', '')} download (re-downloads if a project still uses it)",
                           selected=False, risky=True))
    for base in (HOME / "anaconda3", HOME / "miniconda3", HOME / "opt" / "anaconda3", HOME / "opt" / "miniconda3",
                 HOME / "miniforge3", HOME / ".conda"):
        if (base / "pkgs").is_dir():
            c.append(_item(base / "pkgs", "conda package cache. Safer: run `conda clean --all` (envs keep working; "
                           "real space freed can be less, files are shared with envs)", selected=False, risky=True))
    for p in _children(HOME / ".cache"):
        if str(p) not in seen:
            c.append(_item(p, "Tool cache in ~/.cache (re-downloads when needed)", selected=False, risky=True))
    # Playwright: keep every browser version an installed Playwright still uses; offer the rest.
    pw = HOME / "Library" / "Caches" / "ms-playwright"
    kids = [k for k in _children(pw) if not k.name.startswith(".")]
    if kids:
        used, found = playwright_in_use()
        for k in kids:
            if k.name in used:
                continue
            if found:
                c.append(_item(k, "Old Playwright browser: none of your installed Playwright versions use it", True))
            else:
                c.append(_item(k, "Playwright browser (couldn't find which versions your projects use)", False, risky=True))
    return c


ENV_NAMES = {"venv", ".venv", "ven", "env", ".env"}


def scan_envs(_params):
    """Python virtualenvs and node_modules in project folders (not protected ones)."""
    roots = [HOME / "Desktop", HOME / "Documents", HOME / "Projects", HOME / "Developer", HOME / "code"]
    found = []
    for root in roots:
        if not root.is_dir():
            continue
        base_depth = len(root.parts)
        for dirpath, dirnames, _files in os.walk(root, followlinks=False):
            d = Path(dirpath)
            if inside_protected(d):
                dirnames[:] = []
                continue
            keep = []
            for name in dirnames:
                full = d / name
                if full.is_symlink():
                    continue
                if name == "node_modules" and (d / "package.json").exists():
                    found.append(_item(full, f"node_modules of {d.name} (rebuild: npm install)", False,
                                       {"age_days": _age_days(d)}))
                elif name in ENV_NAMES and (full / "pyvenv.cfg").exists():
                    found.append(_item(full, f"Python env of {d.name} (rebuild: pip install -r requirements.txt)", False,
                                       {"age_days": _age_days(d)}))
                elif not name.startswith(".") and len(full.parts) - base_depth < 5:
                    keep.append(name)
            dirnames[:] = keep
    return [f for f in found if not is_protected(f["path"])]


def _mdls_dates(paths, attr):
    """Spotlight date attribute for each path (None when unknown), asked in batches."""
    out = {}
    paths = [str(p) for p in paths]
    for i in range(0, len(paths), 400):
        chunk = paths[i:i + 400]
        try:
            r = subprocess.run(["/usr/bin/mdls", "-name", attr, "-raw", *chunk],
                               capture_output=True, text=True, timeout=60)
            vals = r.stdout.split("\0")
        except (OSError, subprocess.SubprocessError):
            vals = []
        for j, p in enumerate(chunk):
            v = vals[j].strip() if j < len(vals) else ""
            try:
                out[p] = datetime.datetime.strptime(v, "%Y-%m-%d %H:%M:%S %z").timestamp()
            except ValueError:
                out[p] = None
    return out


def _ago(days):
    if days < 1:
        return "today"
    if days < 60:
        return f"{days} day{'s' if days != 1 else ''} ago"
    if days < 730:
        return f"{days // 30} months ago"
    return f"{days // 365} years ago"


def scan_downloads(params):
    """Downloads you have not opened for `days` days (macOS records when you last opened a file)."""
    days = int(params.get("days", ["60"])[0])
    kids = list(_children(HOME / "Downloads"))
    used = _mdls_dates(kids, "kMDItemLastUsedDate")
    added = _mdls_dates(kids, "kMDItemDateAdded")
    now = time.time()
    items = []
    for p in kids:
        try:
            mtime = p.lstat().st_mtime
        except OSError:
            continue
        got = added.get(str(p)) or mtime
        last = used.get(str(p))
        idle = int((now - (last or got)) / 86400)  # never opened: count from when it was downloaded
        if idle < days:
            continue
        got_days = int((now - got) / 86400)
        if last:
            note = f"Last opened {_ago(idle)} · downloaded {_ago(got_days)}"
        else:
            note = f"Never opened · downloaded {_ago(got_days)}"
        items.append(_item(p, note, False, {"age_days": idle, "unused_days": idle,
                                            "last_opened": last, "downloaded": got}))
    items.sort(key=lambda it: -it["unused_days"])
    return items


def _walk_files(roots, skip_names=("node_modules", ".git", ".Trash"), deadline=None):
    for root in roots:
        if not root.is_dir():
            continue
        for dirpath, dirnames, files in os.walk(root, followlinks=False):
            if deadline and time.time() > deadline:
                return
            d = Path(dirpath)
            dirnames[:] = [n for n in dirnames if n not in skip_names and not (d / n).is_symlink()
                           and not inside_protected(d / n) and not (d / n / "pyvenv.cfg").exists()
                           and (d / n) != HOME / "Library"]
            for f in files:
                yield d / f


def scan_large(params):
    min_mb = int(params.get("min_mb", ["500"])[0])
    limit = min_mb * 1024 * 1024
    items = []
    for fp in _walk_files([HOME], deadline=time.time() + 60):
        try:
            st = fp.lstat()
        except OSError:
            continue
        if st.st_size >= limit and not fp.is_symlink():
            items.append(_item(fp, f"Last changed {_age_days(fp)} days ago", False,
                               {"size": st.st_blocks * 512, "age_days": _age_days(fp)}))
    return items


def _hash(path, limit=None):
    h = hashlib.sha256()
    try:
        with open(path, "rb") as f:
            remaining = limit
            while True:
                chunk = f.read(1024 * 1024 if remaining is None else min(1024 * 1024, remaining))
                if not chunk:
                    break
                h.update(chunk)
                if remaining is not None:
                    remaining -= len(chunk)
                    if remaining <= 0:
                        break
    except OSError:
        return None
    return h.hexdigest()


def scan_dups(params):
    """Identical files (same size + same SHA-256) in Downloads, Documents and Desktop."""
    min_mb = float(params.get("min_mb", ["1"])[0])
    roots = [HOME / "Downloads", HOME / "Documents", HOME / "Desktop"]
    by_size, inodes = {}, set()
    for fp in _walk_files(roots, deadline=time.time() + 90):
        try:
            st = fp.lstat()
        except OSError:
            continue
        if not os.path.isfile(fp) or fp.is_symlink() or st.st_size < min_mb * 1024 * 1024:
            continue
        key = (st.st_dev, st.st_ino)
        if key in inodes:
            continue  # hard link to a file already seen: not a real duplicate
        inodes.add(key)
        by_size.setdefault(st.st_size, []).append((fp, st))
    items = []
    for size, files in by_size.items():
        if len(files) < 2:
            continue
        by_head = {}
        for fp, st in files:
            by_head.setdefault(_hash(fp, 256 * 1024), []).append((fp, st))
        for head, group in by_head.items():
            if head is None or len(group) < 2:
                continue
            by_full = {}
            for fp, st in group:
                by_full.setdefault(_hash(fp), []).append((fp, st))
            for full, same in by_full.items():
                if full is None or len(same) < 2:
                    continue
                same.sort(key=lambda x: (x[1].st_mtime, len(str(x[0]))))
                keep = same[0][0]
                gid = full[:10]
                for n, (fp, st) in enumerate(same):
                    if n == 0:
                        items.append(_item(fp, "Keep: oldest copy", False,
                                           {"size": st.st_blocks * 512, "group": gid, "keep": True}))
                    else:
                        items.append(_item(fp, f"Duplicate of {keep}", True,
                                           {"size": st.st_blocks * 512, "group": gid}))
    return items


def _plist(path):
    try:
        with open(path, "rb") as f:
            return plistlib.load(f)
    except Exception:
        return {}


def scan_hidden(_params):
    """Big things other cleaners miss. Nothing pre-selected; each note says what it is and how old it is."""
    c = []
    lib = HOME / "Library"

    def add(p, note, risky=True):
        age = _age_days(p)
        when = f" · last changed {_ago(age)}" if age is not None else ""
        c.append(_item(p, note + when, False, {"age_days": age}, risky=risky))

    backups = lib / "Application Support" / "MobileSync" / "Backup"
    notes = []
    if backups.exists():
        try:
            os.listdir(backups)
        except PermissionError:
            notes.append("iPhone/iPad backups exist but macOS hides them from apps. To include them, turn on "
                         "Mac Clean Menu in System Settings > Privacy & Security > Full Disk Access, then scan again. "
                         "(Or delete old backups yourself: Finder > your iPhone > Manage Backups.)")
    SCAN_NOTES["hidden"] = notes
    for b in _children(backups):
        info = _plist(b / "Info.plist")
        dev = info.get("Device Name") or info.get("Display Name") or "unknown device"
        add(b, f"iPhone/iPad backup of {dev} (gone for good once the Trash is emptied)")
    for sub in ("iOS DeviceSupport", "watchOS DeviceSupport", "tvOS DeviceSupport", "visionOS DeviceSupport"):
        for d in _children(lib / "Developer" / "Xcode" / sub):
            add(d, f"Xcode debug files for {sub.split()[0]} {d.name} (re-created when that device is connected)", risky=False)
    for d in _children(lib / "Developer" / "CoreSimulator" / "Devices"):
        info = _plist(d / "device.plist")
        if info:
            rt = str(info.get("runtime", "")).rsplit(".", 1)[-1].replace("-", " ")
            add(d, f"Xcode simulator: {info.get('name', d.name)} ({rt})")
    for d in _children(HOME / ".android" / "avd"):
        if d.suffix == ".avd":
            add(d, f"Android emulator {d.stem}")
    for d in _children(lib / "Android" / "sdk" / "system-images"):
        add(d, f"Android emulator system image {d.name} (re-download in Android Studio)")
    raw = lib / "Containers" / "com.docker.docker" / "Data" / "vms" / "0" / "data" / "Docker.raw"
    if raw.exists():
        add(raw, "Docker disk image: holds ALL containers and images. Safer: Docker Desktop > Troubleshoot > Clean / Purge data")
    return c


CATEGORIES = {
    "caches":    {"title": "User Caches", "fn": scan_caches},
    "logs":      {"title": "Logs", "fn": scan_logs},
    "dev":       {"title": "Developer Caches", "fn": scan_dev},
    "envs":      {"title": "Old Project Envs", "fn": scan_envs},
    "downloads": {"title": "Old Downloads", "fn": scan_downloads},
    "large":     {"title": "Large Files", "fn": scan_large},
    "dups":      {"title": "Duplicates", "fn": scan_dups},
    "hidden":    {"title": "Hidden Space", "fn": scan_hidden},
}

SCAN = {}          # category -> {"status", "items", "total", "finished"}
SCAN_NOTES = {}    # category -> extra messages a scan wants to show (e.g. a folder macOS would not let us read)


def run_scan(cat, params):
    with _scan_lock:
        if SCAN.get(cat, {}).get("status") == "scanning":
            return
        SCAN[cat] = {"status": "scanning", "items": [], "total": 0, "started": time.time()}
    try:
        raw = [i for i in CATEGORIES[cat]["fn"](params) if not is_protected(i["path"])]
        need = [i for i in raw if "size" not in i]
        for i, size in zip(need, _pool.map(lambda x: du_bytes(x["path"]), need)):
            i["size"] = size
        raw = [i for i in raw if i["size"] > 0]
        if cat == "dups":
            totals = {}
            for i in raw:
                totals[i["group"]] = totals.get(i["group"], 0) + (0 if i.get("keep") else i["size"])
            raw.sort(key=lambda i: (-totals[i["group"]], i["group"], not i.get("keep")))
        elif cat == "downloads":
            raw.sort(key=lambda i: (-i.get("unused_days", 0), -i["size"]))  # longest unused first
        else:
            raw.sort(key=lambda i: i["size"], reverse=True)
        with _scan_lock:
            for i in raw:
                i["id"] = uuid.uuid4().hex[:12]
                ITEM_INDEX[i["id"]] = i["path"]
            total = sum(i["size"] for i in raw if not i.get("keep"))
            SCAN[cat] = {"status": "done", "items": raw, "total": total, "finished": time.time(),
                         "notes": SCAN_NOTES.pop(cat, [])}
    except Exception as e:  # report, never crash the server
        with _scan_lock:
            SCAN[cat] = {"status": "error", "error": str(e), "items": [], "total": 0}


# ------------------------------------------------------------- disk map ---

def lens_path(raw):
    p = Path(os.path.realpath(os.path.expanduser(raw or str(HOME))))
    if p != HOME and HOME not in p.parents:
        raise ValueError("Disk Map only maps your home folder")
    if not p.is_dir():
        raise ValueError("Not a folder")
    return p


def lens_scan(path):
    kids = _children(path)
    sizes = list(_pool.map(du_bytes, kids))
    items = []
    for k, s in zip(kids, sizes):
        prot = is_protected(k)
        items.append({"id": None if prot else register(k), "name": k.name, "path": str(k), "size": s,
                      "dir": k.is_dir() and not k.is_symlink(), "protected": prot})
    items.sort(key=lambda i: i["size"], reverse=True)
    return {"path": str(path), "parent": str(path.parent) if path != HOME else None,
            "items": items, "total": sum(i["size"] for i in items)}


# ------------------------------------------------------------- uninstaller ---

def _last_used(app):
    out = _run(["mdls", "-raw", "-name", "kMDItemLastUsedDate", str(app)])
    m = re.match(r"(\d{4}-\d{2}-\d{2})", out.strip())
    return m.group(1) if m else None


APP_INDEX = {}


def installed_apps():
    apps = []
    for folder in APP_FOLDERS:
        for app in _children(folder):
            if app.suffix != ".app" or app.is_symlink():
                continue
            bid = _bundle_id(app)
            if bid.startswith("com.apple."):
                continue
            apps.append({"path": str(app), "name": app.stem, "bundle_id": bid,
                         "locked": is_security(app.name + " " + bid)})
    sizes = list(_pool.map(lambda a: du_bytes(a["path"]), apps))
    used = list(_pool.map(lambda a: _last_used(a["path"]), apps))
    running = {a["bundle"] for a in running_apps()}
    for a, s, u in zip(apps, sizes, used):
        a["size"], a["running"] = s, a["path"] in running
        # Spotlight's "last used" is missing for some apps (it resets when an app updates), so also look at
        # when the app's program file was last read and when it last saved its settings; take the latest.
        stamps = []
        if u:
            stamps.append(datetime.datetime.fromisoformat(u).timestamp())
        exe = _plist(Path(a["path"]) / "Contents" / "Info.plist").get("CFBundleExecutable")
        for f, attr in ((Path(a["path"]) / "Contents" / "MacOS" / str(exe), "st_atime"),
                        (HOME / "Library" / "Preferences" / f"{a['bundle_id']}.plist", "st_mtime")):
            try:
                if exe or attr == "st_mtime":
                    stamps.append(getattr(f.stat(), attr))
            except OSError:
                pass
        if a["running"]:
            stamps.append(time.time())
        last = max(stamps) if stamps else None
        a["last_used"] = datetime.date.fromtimestamp(last).isoformat() if last else None
        a["unused_days"] = int((time.time() - last) // 86400) if last else None
        a["id"] = uuid.uuid4().hex[:12]
        APP_INDEX[a["id"]] = a
    apps.sort(key=lambda a: a["size"], reverse=True)
    return apps


def leftovers(app_id):
    a = APP_INDEX.get(app_id)
    if not a:
        raise ValueError("Unknown app, refresh the list")
    if a["locked"]:
        raise ValueError("Company security / IT tool: not removable here")
    L = HOME / "Library"
    bid, name = a["bundle_id"], a["name"]
    cands = []
    if name:
        cands += [L / "Application Support" / name, L / "Caches" / name, L / "Logs" / name]
    if bid:
        cands += [L / "Application Support" / bid, L / "Caches" / bid, L / "Logs" / bid,
                  L / "Preferences" / f"{bid}.plist", L / "Containers" / bid, L / "Application Scripts" / bid,
                  L / "Saved Application State" / f"{bid}.savedState", L / "HTTPStorages" / bid,
                  L / "HTTPStorages" / f"{bid}.binarycookies", L / "WebKit" / bid,
                  L / "Cookies" / f"{bid}.binarycookies"]
        for pat in (L / "Preferences" / "ByHost" / f"{bid}.*.plist", L / "LaunchAgents" / f"{bid}*.plist",
                    L / "Group Containers" / f"*.{bid}", L / "Caches" / f"{bid}.*"):
            cands += [Path(p) for p in glob.glob(str(pat))]
    items, seen = [], set()
    app_item = {"id": register(a["path"]), "path": a["path"], "name": Path(a["path"]).name,
                "size": a["size"], "note": "The app", "selected": True}
    items.append(app_item)
    for p in cands:
        if str(p) in seen or not os.path.lexists(p) or is_protected(p):
            continue
        seen.add(str(p))
        items.append({"id": register(p), "path": str(p), "name": p.name, "size": du_bytes(p),
                      "note": "Leftover in " + str(p.parent).replace(str(HOME), "~"), "selected": True})
    return {"app": a, "items": items}


# ---------------------------------------------------------- startup items ---

STARTUP_INDEX = {}


def _launchctl_disabled():
    out = _run(["launchctl", "print-disabled", f"gui/{UID}"])
    d = {}
    for m in re.finditer(r'"([^"]+)" => (disabled|enabled|true|false)', out):
        d[m.group(1)] = m.group(2) in ("disabled", "true")
    return d


def login_items():
    script = ('set out to ""\ntell application "System Events"\nrepeat with li in login items\n'
              'set out to out & (name of li) & tab & (path of li) & linefeed\nend repeat\nend tell\nreturn out')
    r = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=20)
    if r.returncode != 0:
        return None, r.stderr.strip()[:200]
    items = []
    for line in r.stdout.splitlines():
        if "\t" in line:
            name, path = line.split("\t", 1)
            path = "" if path == "missing value" else path
            items.append({"name": name, "path": path, "security": is_security(name + " " + path)})
    return items, ""


def startup_items():
    disabled = _launchctl_disabled()
    loaded = set()
    for line in _run(["launchctl", "list"]).splitlines()[1:]:
        cols = line.split("\t")
        if len(cols) == 3:
            loaded.add(cols[2])
    groups = {"user": [], "system": []}
    for scope, folder in (("user", HOME / "Library" / "LaunchAgents"),
                          ("system", Path("/Library/LaunchAgents")), ("system", Path("/Library/LaunchDaemons"))):
        for f in sorted(folder.glob("*.plist")):
            try:
                pl = plistlib.loads(f.read_bytes())
            except Exception:
                pl = {}
            label = pl.get("Label") or f.stem
            prog = pl.get("Program") or (pl.get("ProgramArguments") or [""])[0]
            item = {"id": uuid.uuid4().hex[:12], "label": label, "program": prog, "plist": str(f),
                    "kind": "Daemon" if "Daemons" in str(folder) else "Agent",
                    "enabled": not disabled.get(label, False) and not pl.get("Disabled", False),
                    "loaded": label in loaded, "security": is_security(label + " " + prog)}
            STARTUP_INDEX[item["id"]] = item
            groups[scope].append(item)
    logins, err = login_items()
    for li in logins or []:
        li["id"] = uuid.uuid4().hex[:12]
        STARTUP_INDEX[li["id"]] = dict(li, kind="Login item")
    return {"login": logins, "login_error": err, "user": groups["user"], "system": groups["system"]}


def toggle_agent(item_id, enable):
    it = STARTUP_INDEX.get(item_id)
    if not it or it.get("kind") != "Agent" or not it["plist"].startswith(str(HOME / "Library" / "LaunchAgents")):
        return {"ok": False, "error": "Only your own launch agents can be changed here"}
    if it["security"]:
        return {"ok": False, "error": "Company security / IT tool: left alone"}
    label = it["label"]
    if not re.fullmatch(r"[A-Za-z0-9.\-_]+", label):
        return {"ok": False, "error": "Unusual label, change it yourself"}
    if enable:
        r = subprocess.run(["launchctl", "enable", f"gui/{UID}/{label}"], capture_output=True, text=True)
        subprocess.run(["launchctl", "bootstrap", f"gui/{UID}", it["plist"]], capture_output=True, text=True)
    else:
        r = subprocess.run(["launchctl", "disable", f"gui/{UID}/{label}"], capture_output=True, text=True)
        subprocess.run(["launchctl", "bootout", f"gui/{UID}/{label}"], capture_output=True, text=True)
    it["enabled"] = enable
    return {"ok": r.returncode == 0, "error": r.stderr.strip()[:200]}


def remove_login_item(item_id):
    it = STARTUP_INDEX.get(item_id)
    if not it or it.get("kind") != "Login item":
        return {"ok": False, "error": "Unknown login item, refresh"}
    if it["security"]:
        return {"ok": False, "error": "Company security / IT tool: left alone"}
    name = it["name"]
    if '"' in name or "\\" in name:
        return {"ok": False, "error": "Unusual name, remove it in System Settings"}
    r = subprocess.run(["osascript", "-e", f'tell application "System Events" to delete login item "{name}"'],
                       capture_output=True, text=True, timeout=20)
    return {"ok": r.returncode == 0, "error": r.stderr.strip()[:200]}


# ----------------------------------------------------------------- clean ---

def load_history():
    return load_json(HISTORY_FILE, [])


_hist_lock = threading.Lock()


def _as_str(s):
    """Escape text for an AppleScript string literal."""
    return s.replace("\\", "\\\\").replace('"', '\\"')


_TRASH_MOVED = re.compile(r'^# Moved ".*" to "(.*)"\s*$', re.M)


def _trash(path):
    """Move one path to the Trash. Returns (completed process, the exact name it got in the Trash or None).
    The name matters: the Trash renames clashes ("x.txt 13-21-58-359.txt"), and Put back / Empty must only
    ever touch the item Mac Clean itself put there."""
    r = subprocess.run([TRASH_BIN, "-v", path], capture_output=True, text=True, timeout=900)
    m = _TRASH_MOVED.search(r.stdout or "")
    return r, (Path(m.group(1)).name if m else None)


def _admin_run(shell_cmd, prompt):
    """Run one shell command through the standard macOS admin dialog (password / Touch ID).
    Mac Clean never sees the password. Returns an error text, or "" on success."""
    script = 'do shell script "%s" with prompt "%s" with administrator privileges' % (_as_str(shell_cmd), _as_str(prompt))
    r = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=300)
    if r.returncode != 0:
        return "Cancelled" if "-128" in r.stderr else (r.stderr.strip()[:200] or "Admin step failed")
    return ""


def _owner_snapshot(root):
    """Owner (uid, gid) of the app bundle and everything inside it, read before changing anything."""
    snap = {}
    st = os.lstat(root)
    snap[root] = (st.st_uid, st.st_gid)
    for d, dirs, files in os.walk(root, followlinks=False):
        for n in dirs + files:
            p = os.path.join(d, n)
            try:
                st = os.lstat(p)
                snap[p] = (st.st_uid, st.st_gid)
            except OSError:
                pass
    return snap


def _admin_restore_owners(root, snap):
    """Put back the exact owners recorded by _owner_snapshot (one admin prompt)."""
    from collections import Counter
    import shlex
    common = Counter(snap.values()).most_common(1)[0][0]
    cmds = ["/usr/sbin/chown -R %d:%d %s" % (common[0], common[1], shlex.quote(root))]
    cmds += ["/usr/sbin/chown -h %d:%d %s" % (u, g, shlex.quote(p)) for p, (u, g) in snap.items() if (u, g) != common]
    return _admin_run(" && ".join(cmds),
                      "Mac Clean could not move %s to the Trash. Enter your password to give it back its original owner."
                      % Path(root).name)


def _admin_trash_app(app_path):
    """Trash a system-owned app: record its owners, take ownership (admin dialog), trash it as you.
    If the Trash step then fails, the original owners are put back so the app is left exactly as it was.
    Returns (trash process or None, trash name, error text)."""
    user = os.environ.get("USER") or HOME.name
    import shlex
    snap = _owner_snapshot(app_path)
    err = _admin_run("/usr/sbin/chown -R %s %s" % (shlex.quote(user), shlex.quote(app_path)),
                     "Mac Clean needs your admin password to move %s to the Trash." % Path(app_path).name)
    if err:
        return None, None, err
    r, name = _trash(app_path)
    if r.returncode == 0 and not os.path.lexists(app_path):
        return r, name, ""
    undo = _admin_restore_owners(app_path, snap)
    why = (r.stderr or r.stdout or "Could not move to Trash").strip()[:200]
    return r, None, why + (" (original owner restored)" if not undo else " (could not restore original owner: %s)" % undo)


def clean(ids, auto=False):
    moved, failed = [], []
    for item_id in ids:
        with _scan_lock:
            path = ITEM_INDEX.get(item_id)
        if not path:
            failed.append({"id": item_id, "error": "Not from a scan, refused"})
            continue
        if is_protected(path):
            failed.append({"id": item_id, "path": path, "error": "Protected, refused"})
            continue
        if not os.path.lexists(path):
            failed.append({"id": item_id, "path": path, "error": "Already gone"})
            continue
        size = du_bytes(path)
        try:
            ino = os.lstat(path).st_ino  # identity check before Put back / Empty ever touch it again
        except OSError:
            ino = None
        r, trash_name = _trash(path)
        p = _norm(path)
        if os.path.lexists(path) and not auto and p.suffix == ".app" and p.parent == Path("/Applications"):
            # System-owned app (installed by a .pkg or the App Store): ask for admin rights the macOS way.
            r, trash_name, admin_err = _admin_trash_app(str(p))
            if admin_err:
                failed.append({"id": item_id, "path": path, "error": admin_err})
                continue
        if r.returncode == 0 and not os.path.lexists(path):
            moved.append({"id": item_id, "path": path, "size": size, "trash_name": trash_name, "ino": ino})
            with _scan_lock:
                ITEM_INDEX.pop(item_id, None)
        else:
            err = (r.stderr or r.stdout or "Could not move to Trash").strip()[:200]
            if path.startswith("/Applications/"):
                err += " (if macOS blocked it, allow Mac Clean Menu under System Settings > Privacy & Security > App Management)"
            failed.append({"id": item_id, "path": path, "error": err})
    if moved:
        with _hist_lock:
            h = load_history()
            h.append({"time": time.time(), "freed": sum(m["size"] for m in moved), "auto": auto,
                      "items": [{"path": m["path"], "size": m["size"], "trash_name": m["trash_name"], "ino": m["ino"]}
                                for m in moved]})
            save_json(HISTORY_FILE, h[-300:])
        with _scan_lock:
            gone = {m["id"] for m in moved}
            for s in SCAN.values():
                s["items"] = [i for i in s.get("items", []) if i["id"] not in gone]
                s["total"] = sum(i["size"] for i in s["items"] if not i.get("keep"))
    return {"moved": moved, "failed": failed, "freed": sum(m["size"] for m in moved)}


# ------------------------------------------------------------------ trash ---

_trash_count = {"value": None, "at": 0, "busy": False}


def _refresh_trash_count():
    # Asking Finder can wait on a one-time macOS permission prompt, so it never runs in a request.
    out = _run(["osascript", "-e", 'tell application "Finder" to count items of trash'], timeout=120).strip()
    with _stats_lock:
        if out.isdigit():
            _trash_count["value"] = int(out)
        _trash_count.update(at=time.time(), busy=False)


def trash_info(fresh=False, want_count=False):
    # The item count asks Finder (one-time macOS "control Finder" prompt), so only do it when the
    # Trash page asks for it; the widget and dashboard only need Mac Clean's own history.
    with _stats_lock:
        stale = fresh or time.time() - _trash_count["at"] > 20
        if (want_count or fresh) and stale and not _trash_count["busy"]:
            _trash_count["busy"] = True
            threading.Thread(target=_refresh_trash_count, daemon=True).start()
        count = _trash_count["value"]
    moved = sum(i["size"] for _, i in _ours_in_trash())
    return {"count": count, "moved_by_us": moved, "last_empty": load_settings()["last_trash_empty"] or None}


def _ours_in_trash():
    """(run, item) pairs Mac Clean moved to the Trash that are still there as far as it knows:
    not put back, not deleted by Mac Clean, and not older than the last time the whole Trash was emptied."""
    since = load_settings()["last_trash_empty"]
    return [(r, i) for r in load_history() if r["time"] > since
            for i in r.get("items", []) if not i.get("restored") and not i.get("purged")]


def _mark_items(key, done):
    """Stamp history items (matched by run time + path) with key = now."""
    if not done:
        return
    with _hist_lock:
        h = load_history()
        for r in h:
            for i in r.get("items", []):
                if (round(r["time"], 3), i["path"]) in done:
                    i[key] = time.time()
        save_json(HISTORY_FILE, h)


def _delete_tree(p):
    def unlock(func, path, _exc):
        os.chmod(path, 0o700)
        func(path)
    if os.path.isdir(p) and not os.path.islink(p):
        shutil.rmtree(p, onerror=unlock)
    else:
        os.remove(p)


def empty_ours():
    """Permanently delete only the items Mac Clean itself put in the Trash, found by the exact name the Trash
    gave each one. Everything else you trashed stays. Finder takes each item out of the Trash into a fresh
    folder, then Mac Clean deletes exactly that item."""
    before = disk_stats()["free"]
    with _restore_lock:
        names = set(_trash_names())
        ours = _ours_in_trash()
        deleted, gone, skipped, failed = set(), set(), 0, []
        stage = None
        for run, it in ours:
            key = (round(run["time"], 3), it["path"])
            tn = it.get("trash_name")
            if not tn:
                base = Path(it["path"]).name
                if any(n == base or n.startswith(base + " ") for n in names):
                    skipped += 1      # cleaned by an older version: no exact name, so never guess or delete
                else:
                    gone.add(key)     # nothing like it in the Trash any more: just stop counting it
                continue
            if tn not in names:
                gone.add(key)         # already emptied or taken out by you
                continue
            if stage is None:
                stage = _fresh_stage()
                if not stage:
                    return {"ok": False, "error": "Could not create a working folder"}
            if not _finder_move_from_trash(tn, stage) or not os.path.lexists(stage / tn):
                failed.append(it["path"])
                continue
            if not _same_item(stage / tn, it):
                _trash(str(stage / tn))   # not ours (same name, different file): straight back to the Trash
                gone.add(key)
                continue
            try:
                _delete_tree(stage / tn)
                deleted.add(key)
                names.discard(tn)
            except OSError as e:
                failed.append("%s (%s)" % (it["path"], e.strerror))
        if stage:
            _remove_stage(stage)      # only removed when empty; anything left is shown to you, never deleted
        _mark_items("purged", deleted | gone)
    trash_info(fresh=True)
    time.sleep(1)
    res = {"ok": not failed, "freed": max(0, disk_stats()["free"] - before), "deleted": len(deleted),
           "skipped_old": skipped, "failed": failed[:20]}
    if failed:
        res["error"] = "%d item(s) could not be deleted" % len(failed)
        if stage and stage.exists():
            res["error"] += "; they are in %s" % stage
    return res


def _same_item(p, it):
    """True when p is the very file/folder Mac Clean trashed (same inode; moves within a disk keep it)."""
    if it.get("ino") is None:
        return False
    try:
        return os.lstat(p).st_ino == it["ino"]
    except OSError:
        return False


def _remove_stage(d):
    """Remove a working folder only if nothing but Finder's .DS_Store is left in it."""
    try:
        ds = d / ".DS_Store"
        if ds.exists() and [x.name for x in d.iterdir()] == [".DS_Store"]:
            ds.unlink()
        d.rmdir()
    except OSError:
        pass


def _fresh_stage():
    # Finder can't write into hidden folders or some Library folders, so use a new visible folder.
    for parent in (APP_DIR, HOME / "Downloads"):
        d = parent / ("Mac Clean emptying %d" % int(time.time() * 1000))
        try:
            d.mkdir()
            return d
        except OSError:
            continue
    return None


def empty_trash():
    """Empty the whole Trash, including things you trashed yourself (only when you choose that explicitly)."""
    before = disk_stats()["free"]
    r = subprocess.run(["osascript", "-e", 'with timeout of 900 seconds\ntell application "Finder" to empty trash\nend timeout'],
                       capture_output=True, text=True, timeout=960)
    if r.returncode != 0:
        return {"ok": False, "error": r.stderr.strip()[:200] or "Finder could not empty the Trash"}
    update_settings(last_trash_empty=time.time())
    trash_info(fresh=True)
    time.sleep(1)
    return {"ok": True, "freed": max(0, disk_stats()["free"] - before)}


# --------------------------------------------------- auto-clean + history ---

def _running_names():
    names = set()
    for a in running_apps():
        names.add(a["name"].lower())
        if a["bundle_id"]:
            names.add(a["bundle_id"].lower())
    return names


def autoclean_run():
    """Safe auto-clean: pre-selected, non-risky caches/logs/dev items of apps that aren't running."""
    for cat in ("caches", "logs", "dev"):
        run_scan(cat, {})
    running = _running_names()
    ids = []
    with _scan_lock:
        for cat in ("caches", "logs", "dev"):
            for i in SCAN.get(cat, {}).get("items", []):
                n = i["name"].lower()
                busy = n in running or any(n and (n in r or r in n) for r in running if len(r) > 3)
                if i["selected"] and not i.get("risky") and not busy:
                    ids.append(i["id"])
    res = clean(ids, auto=True)
    update_settings(last_autoclean=time.time())
    if res["freed"] > 0:
        notify("Mac Clean", f"Auto-clean moved {res['freed'] / 1e9:.1f} GB of caches and logs to the Trash.")
    return res


def record_disk():
    h = load_json(DISK_HISTORY_FILE, [])
    d = disk_stats()
    h.append({"t": int(time.time()), "free": d["free"], "total": d["total"]})
    cutoff = time.time() - 90 * 86400
    save_json(DISK_HISTORY_FILE, [x for x in h if x["t"] >= cutoff])


def background_loop():
    last_disk = last_wifi = 0
    while True:
        try:
            if time.time() - last_disk >= 3600:
                record_disk()
                last_disk = time.time()
            if time.time() - last_wifi >= 300:   # Wi-Fi signal every 5 minutes, kept 7 days, on this Mac only
                last_wifi = time.time()
                record_wifi()
            s = load_settings()
            if s["autoclean"] and time.time() - s["last_autoclean"] >= s["autoclean_days"] * 86400:
                autoclean_run()
        except Exception:
            pass
        try:
            check_alerts()
        except Exception:
            pass
        time.sleep(60)


# ------------------------------------------------------------------- undo ---

_restore_lock = threading.Lock()


def _trash_names():
    script = ('set AppleScript\'s text item delimiters to linefeed\n'
              'tell application "Finder" to set n to name of every item of trash\nreturn n as text')
    out = _run(["osascript", "-e", script], timeout=120)
    return [x for x in out.split("\n") if x.strip()]


def _finder_move_from_trash(name, folder):
    script = (f'tell application "Finder" to move (item "{_as_str(name)}" of trash) '
              f'to (POSIX file "{_as_str(str(folder))}" as alias)')
    r = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=900)
    return r.returncode == 0


def _put_back(it, names):
    """Move one item Mac Clean trashed back to where it was. Returns an error text or None.
    Only the exact Trash name Mac Clean recorded is used, and the item must be the same file (inode) before it
    is put back, so something else you trashed with a similar name is never moved."""
    dest = Path(it["path"])
    if os.path.lexists(dest):
        return "Something is already at %s; left the Trash item where it is" % dest
    name = it.get("trash_name")
    if not name:
        return "Cleaned by an older Mac Clean version: open the Trash in Finder, right-click it, Put Back"
    if name not in names:
        return "Not in the Trash any more (the Trash was emptied)"
    stage = _fresh_stage()
    if not stage:
        return "Could not create a working folder"
    try:
        if not _finder_move_from_trash(name, stage) or not os.path.lexists(stage / name):
            return "Finder could not take it out of the Trash (allow Mac Clean Menu to control Finder)"
        names.remove(name)
        if not _same_item(stage / name, it):
            _trash(str(stage / name))
            return "The Trash item with that name is a different file now; left it in the Trash"
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(stage / name), str(dest))
    finally:
        _remove_stage(stage)
    return None if os.path.lexists(dest) else "Could not put it back"


def restore(run_time, path=None):
    """Put back items of one clean run (or a single item of it), only paths Mac Clean recorded itself."""
    with _restore_lock:
        h = load_history()
        run = next((r for r in h if abs(r["time"] - float(run_time)) < 0.001), None)
        if not run:
            raise ValueError("Unknown clean run")
        todo = [i for i in run["items"] if not i.get("restored") and not i.get("purged") and (path is None or i["path"] == path)]
        if not todo:
            raise ValueError("Nothing to put back")
        names = _trash_names()
        done, failed = [], []
        for it in todo:
            err = _put_back(it, names)
            if err:
                failed.append({"path": it["path"], "error": err})
            else:
                it["restored"] = time.time()
                done.append(it["path"])
        with _hist_lock:
            fresh = load_history()
            for r in fresh:
                if abs(r["time"] - run["time"]) < 0.001:
                    for i in r["items"]:
                        if i["path"] in done:
                            i["restored"] = time.time()
            save_json(HISTORY_FILE, fresh)
        return {"restored": done, "failed": failed}


# ------------------------------------------------------- battery & health ---

def health_info():
    info = {"battery": None, "disk": [], "snapshots": [], "energy": [], "thermal": thermal_power()}
    try:
        regs = plistlib.loads(_run(["ioreg", "-rn", "AppleSmartBattery", "-a"]).encode() or b"<plist/>")
    except Exception:
        regs = []
    b = regs[0] if isinstance(regs, list) and regs else None
    if b:
        design = b.get("DesignCapacity") or 0
        full = b.get("AppleRawMaxCapacity") or b.get("NominalChargeCapacity") or 0
        bat = {"cycles": b.get("CycleCount"), "design_cycles": b.get("DesignCycleCount9C") or 1000,
               "design_mah": design, "full_mah": full,
               "capacity_pct": round(100 * full / design) if design and full else None,
               "temp_c": round(b["Temperature"] / 100, 1) if b.get("Temperature") else None,
               "charging": bool(b.get("IsCharging")), "plugged": bool(b.get("ExternalConnected")),
               "condition": None}
        try:
            sp = json.loads(_run(["system_profiler", "SPPowerDataType", "-json"], timeout=30) or "{}")
            for x in sp.get("SPPowerDataType", []):
                h = x.get("sppower_battery_health_info") or {}
                if h:
                    bat["condition"] = h.get("sppower_battery_health")
                    mc = str(h.get("sppower_battery_health_maximum_capacity", "")).rstrip("%")
                    if mc.isdigit():
                        bat["capacity_pct"] = int(mc)
        except ValueError:
            pass
        info["battery"] = bat
    try:
        nv = json.loads(_run(["system_profiler", "SPNVMeDataType", "SPSerialATADataType", "-json"], timeout=30) or "{}")
        for key in ("SPNVMeDataType", "SPSerialATADataType"):
            for ctrl in nv.get(key, []):
                for d in ctrl.get("_items", []):
                    info["disk"].append({"name": d.get("_name") or d.get("device_model") or "Disk",
                                         "smart": d.get("smart_status") or "Unknown",
                                         "size": d.get("size") or ""})
    except ValueError:
        pass
    if not info["disk"]:
        m = re.search(r"SMART Status:\s+(.+)", _run(["diskutil", "info", "disk0"]))
        info["disk"].append({"name": "Internal disk", "smart": m.group(1).strip() if m else "Unknown", "size": ""})
    for line in _run(["tmutil", "listlocalsnapshots", "/"], timeout=20).splitlines():
        m = re.search(r"(\d{4}-\d{2}-\d{2}-\d{6})", line)
        if m:
            info["snapshots"].append(m.group(1))
    out = _run(["top", "-l", "2", "-n", "10", "-o", "power", "-stats", "pid,command,power"], timeout=20)
    rows = out.split("PID")[-1].splitlines()[1:] if "PID" in out else []
    for line in rows:
        parts = line.split()
        if len(parts) >= 3:
            try:
                pw = float(parts[-1])
            except ValueError:
                continue
            if pw > 0:
                info["energy"].append({"name": " ".join(parts[1:-1]), "power": pw})
    return info


# ----------------------------------------------------------------- alerts ---

_cpu_hot = {}   # process name -> consecutive minutes over 80% CPU


def _alert_once(key, hours, title, text):
    times = dict(load_settings().get("alert_times") or {})
    if time.time() - times.get(key, 0) < hours * 3600:
        return
    times[key] = time.time()
    update_settings(alert_times=times)
    notify(title, text)


def check_alerts():
    s = load_settings()
    mem = memory_stats()
    if s["alert_cpu"]:
        hot = set()
        for line in _run(["ps", "-Aceo", "pid=,pcpu=,rss=,comm="]).splitlines():
            parts = line.split(None, 3)
            if len(parts) < 4 or int(parts[0]) == os.getpid():
                continue
            cpu, rss, name = float(parts[1]), int(parts[2]) * 1024, parts[3].strip()
            if name in ("kernel_task", "WindowServer", "launchd") or is_security(name):
                continue  # system parts and company security tools can't be quit, so don't nag about them
            if cpu >= 80:
                hot.add(name)
                _cpu_hot[name] = _cpu_hot.get(name, 0) + 1
                if _cpu_hot[name] >= 5:
                    _alert_once("cpu:" + name, 6, "Mac Clean: app using a lot of CPU",
                                f"{name} has used over 80% CPU for 5+ minutes. Quit it in Mac Clean > Free Memory if you don't need it.")
            if mem["total"] and rss > 0.25 * mem["total"]:
                _alert_once("mem:" + name, 6, "Mac Clean: app using a lot of memory",
                            f"{name} is using {rss / 2**30:.1f} GB of memory. Quitting and reopening it usually frees it.")
        for name in list(_cpu_hot):
            if name not in hot:
                _cpu_hot.pop(name)
    ra = restart_advice(mem)
    if s["alert_restart"] and ra["advise"]:
        _alert_once("restart", 24, "Mac Clean: restart to speed up",
                    f"Your Mac is {ra['reason']}. A restart clears memory and swap and makes it fast again.")
    if s["alert_weekly"]:
        now = time.time()
        if not s["last_weekly"]:
            update_settings(last_weekly=now)
        elif now - s["last_weekly"] >= 7 * 86400:
            update_settings(last_weekly=now)
            try:
                check = " " + weekly_check()
            except Exception:
                check = ""
            freed = sum(r["freed"] for r in load_history() if r["time"] >= s["last_weekly"])
            dh = [x for x in load_json(DISK_HISTORY_FILE, []) if x["t"] >= s["last_weekly"]]
            change = (dh[-1]["free"] - dh[0]["free"]) if len(dh) >= 2 else 0
            free_now = disk_stats()["free"]
            msg = f"This week Mac Clean moved {freed / 1e9:.1f} GB to the Trash. Free space now {free_now / 1e9:.0f} GB"
            msg += f" ({'+' if change >= 0 else '-'}{abs(change) / 1e9:.1f} GB this week)." if dh else "."
            notify("Mac Clean weekly health check", msg + check)


# ------------------------------------------------------- speed & network ---

def restart_advice(mem=None, up=None):
    """Should the person restart? Long uptime or a nearly full swap both slow a Mac down; a restart clears both."""
    mem = mem or memory_stats()
    up = uptime_seconds() if up is None else up
    days = (up or 0) / 86400
    swap = mem["swap_used"] / mem["swap_total"] if mem.get("swap_total") else 0
    reasons = []
    if days >= 7:
        reasons.append(f"on for {int(days)} days")
    if swap >= 0.8 and days >= 2:
        reasons.append(f"swap {mem['swap_used'] / 2**30:.0f} GB of {mem['swap_total'] / 2**30:.0f} GB")
    return {"advise": bool(reasons), "days": round(days, 1), "swap_pct": round(swap * 100),
            "reason": " and ".join(reasons)}


def restart_mac():
    # The normal macOS restart: every app is asked to quit, and one with unsaved work can cancel it.
    r = subprocess.run(["osascript", "-e", 'tell application "System Events" to restart'],
                       capture_output=True, text=True, timeout=60)
    return {"ok": r.returncode == 0, "error": r.stderr.strip()[:200]}


def _dbm(text, which):
    m = re.findall(r"(-?\d+)\s*dBm", text or "")
    return int(m[which]) if len(m) > which else None


def wifi_info():
    """Wi-Fi link from macOS's own report. Network names are hidden by macOS without Location access; not needed."""
    out = {"connected": False}
    try:
        d = json.loads(_run(["system_profiler", "SPAirPortDataType", "-json"], timeout=30) or "{}")
        ifaces = d["SPAirPortDataType"][0]["spairport_airport_interfaces"]
    except (ValueError, KeyError, IndexError):
        return out
    for i in ifaces:
        if i.get("spairport_supported_phymodes"):
            out["supports"] = i["spairport_supported_phymodes"]
        cur = i.get("spairport_current_network_information")
        if not cur or "spairport_network_channel" not in cur:
            continue
        ch = str(cur.get("spairport_network_channel", ""))
        band = "6 GHz" if "6GHz" in ch else "5 GHz" if "5GHz" in ch else "2.4 GHz" if "2GHz" in ch else "?"
        width = re.search(r"(\d+)MHz", ch)
        out.update(connected=True, band=band, channel=ch.split(" ")[0], width=int(width.group(1)) if width else None,
                   standard=cur.get("spairport_network_phymode"), rate=cur.get("spairport_network_rate"),
                   signal=_dbm(cur.get("spairport_signal_noise"), 0), noise=_dbm(cur.get("spairport_signal_noise"), 1),
                   security=str(cur.get("spairport_security_mode", "")).replace("spairport_security_mode_", "").replace("_", " "))
        bands = []
        for n in i.get("spairport_airport_other_local_wireless_networks", []):
            c = str(n.get("spairport_network_channel", ""))
            bands.append("6 GHz" if "6GHz" in c else "5 GHz" if "5GHz" in c else "2.4 GHz")
        out["nearby_bands"] = sorted(set(bands))
    return out


def _default_interface():
    m = re.search(r"interface:\s*(\S+)", _run(["route", "-n", "get", "default"]))
    return m.group(1) if m else None


def network_info():
    wifi = wifi_info()
    dev = _default_interface()
    services, active = [], None
    for name, port_dev in re.findall(r"\(\d+\)\s*(.+)\n\(Hardware Port: [^,]+, Device: ([^)]*)\)",
                                     _run(["networksetup", "-listnetworkserviceorder"])):
        services.append({"name": name.strip(), "device": port_dev})
        if port_dev == dev:
            active = name.strip()
    advice = []
    if wifi.get("connected") and dev == "en0":
        sup = wifi.get("supports", "")
        if wifi["band"] == "2.4 GHz":
            if "5 GHz" in wifi.get("nearby_bands", []) or "6 GHz" in wifi.get("nearby_bands", []):
                advice.append({"lvl": "warn", "t": f"You are on slow 2.4 GHz Wi-Fi ({wifi.get('rate')} Mbps link)",
                               "b": "A 5 GHz network is in range. If it is your router's (often named …_5G), join it: "
                                    "usually 3 to 8 times faster up close. "
                                    "Then turn off Auto-Join for the 2.4 GHz one: System Settings → Wi-Fi → Details."})
            else:
                advice.append({"lvl": "warn", "t": "Your router only offers slow 2.4 GHz Wi-Fi",
                               "b": f"Link speed is {wifi.get('rate')} Mbps. This Mac supports {'Wi-Fi 6 (ax)' if 'ax' in sup else 'faster Wi-Fi'}; "
                                    "a dual-band or Wi-Fi 6 router (or turning on 5 GHz in the router settings) would be several times faster."})
        if wifi.get("width") == 20 and wifi["band"] != "2.4 GHz":
            advice.append({"lvl": "warn", "t": "Narrow 20 MHz channel",
                           "b": "In the router settings, set 5 GHz channel width to 80 MHz for more speed."})
        sig = wifi.get("signal")
        if sig is not None and sig < -70:
            advice.append({"lvl": "bad", "t": f"Weak signal ({sig} dBm)",
                           "b": "Move closer to the router, or use a cable or iPhone USB tethering for steady speed."})
        elif sig is not None and sig >= -60 and wifi["band"] != "2.4 GHz":
            advice.append({"lvl": "good", "t": "Wi-Fi looks good", "b": f"Strong signal ({sig} dBm) on {wifi['band']}."})
    if not advice and dev and dev != "en0":
        advice.append({"lvl": "good", "t": f"Using {active or dev}", "b": "Wired / USB connections are the steadiest."})
    return {"wifi": wifi, "interface": dev, "active": active, "services": services, "advice": advice,
            "note": "macOS uses one connection at a time (the first one in the list that works). The others are backups."}


def network_usage():
    """Bytes per second per process over the last second (macOS's nettop), biggest first."""
    out = _run(["nettop", "-P", "-d", "-L", "2", "-s", "1", "-x", "-J", "bytes_in,bytes_out"], timeout=15)
    names = {}  # nettop cuts names to 15 characters: use the app / program name from ps instead
    for line in _run(["ps", "-axo", "pid=,comm="]).splitlines():
        pid, _, comm = line.strip().partition(" ")
        comm = comm.strip()
        i = comm.find(".app/")
        names[pid] = Path(comm[:i + 4]).stem if i >= 0 else os.path.basename(comm)
    blocks = out.split(",bytes_in,bytes_out,")
    rows = {}
    for line in (blocks[-1] if len(blocks) > 1 else "").splitlines():
        parts = line.strip().rstrip(",").rsplit(",", 2)
        if len(parts) != 3 or "." not in parts[0]:
            continue
        short, _, pid = parts[0].rpartition(".")
        name = names.get(pid) or short
        try:
            din, dout = int(parts[1]), int(parts[2])
        except ValueError:
            continue
        r = rows.setdefault(name, {"name": name, "down": 0, "up": 0})
        r["down"] += din
        r["up"] += dout
    top = sorted(rows.values(), key=lambda r: r["down"] + r["up"], reverse=True)
    return [r for r in top if r["down"] + r["up"] > 0][:15]


def speed_test():
    """Apple's built-in network test (networkQuality). Only runs when you click: it uses the internet."""
    r = subprocess.run(["networkQuality", "-c"], capture_output=True, text=True, timeout=120)
    try:
        d = json.loads(r.stdout)
    except ValueError:
        raise RuntimeError((r.stderr or "Speed test failed").strip()[:200])
    return {"down_mbps": round(d.get("dl_throughput", 0) / 1e6, 1), "up_mbps": round(d.get("ul_throughput", 0) / 1e6, 1),
            "rpm": round(d.get("responsiveness") or d.get("dl_responsiveness") or 0) or None, "latency_ms": d.get("base_rtt"),
            "interface": d.get("interface_name"), "time": time.time()}


# ------------------------------------------------------------ hogs -------

def _frontmost_bundle():
    asn = _run(["lsappinfo", "front"]).strip()
    m = re.search(r'"LSBundlePath"\s*=\s*"([^"]+)"', _run(["lsappinfo", "info", "-only", "bundlepath", asn])) if asn else None
    return m.group(1) if m else None


def hogs():
    """CPU and memory per app family (all of an app's helper processes added up) and per command-line tool,
    which apps are busy in the background, and how many browser tabs are open."""
    front = _frontmost_bundle()
    apps, tools, tabs = {}, {}, {}
    me = os.getpid()
    for line in _run(["ps", "-axo", "pid=,pcpu=,rss=,comm="]).splitlines():
        parts = line.strip().split(None, 3)
        if len(parts) < 4 or int(parts[0]) == me:
            continue
        cpu, rss, comm = float(parts[1]), int(parts[2]) * 1024, parts[3]
        base = os.path.basename(comm)
        i = comm.find(".app/")
        if i >= 0 and "Helper" in base and "Renderer" in base:   # one per tab / extension in Chromium browsers
            browser = Path(comm[:i + 4]).stem
            tabs[browser] = tabs.get(browser, 0) + 1
        if i >= 0:
            bundle = comm[:i + 4]
            if bundle.startswith(("/System/", "/Library/Apple/")):
                continue
            g = apps.setdefault(bundle, {"name": Path(bundle).stem, "bundle": bundle, "cpu": 0.0, "mem": 0, "procs": 0})
        elif comm.startswith(("/usr/", "/System/", "/sbin/", "/bin/")) or base in ("kernel_task", "launchd"):
            continue
        else:
            g = tools.setdefault(base, {"name": base, "cpu": 0.0, "mem": 0, "procs": 0})
        g["cpu"] += cpu
        g["mem"] += rss
        g["procs"] += 1
    fam = []
    for g in apps.values():
        g["front"] = g["bundle"] == front
        g["security"] = is_security(g["name"] + " " + g["bundle"])
        g["background_busy"] = not g["front"] and g["cpu"] >= 10
        g["bundle_id"] = _bundle_id(g["bundle"])
        g["terminal"] = _is_terminal(g["name"], g["bundle_id"])
        g["itself"] = g["bundle_id"] == "local.macclean.menu" or g["name"] == "Python"
        g["id"] = uuid.uuid4().hex[:12]
        QUIT_INDEX[g["id"]] = g
        fam.append(g)
    fam.sort(key=lambda g: (g["cpu"], g["mem"]), reverse=True)
    tl = sorted(tools.values(), key=lambda g: (g["cpu"], g["mem"]), reverse=True)
    browsers = ("chrome", "edge", "brave", "arc", "chromium", "opera", "vivaldi", "comet", "dia", "browser")
    tabs = {b: n for b, n in tabs.items() if any(w in b.lower() for w in browsers)}
    return {"apps": fam[:15], "tools": [t for t in tl if t["mem"] > 50 * 2**20 or t["cpu"] >= 5][:12],
            "tabs": [{"browser": b, "count": n} for b, n in sorted(tabs.items(), key=lambda x: -x[1])],
            "front": Path(front).stem if front else None}


# -------------------------------------------------------- spotlight -------

_SPOTLIGHT_HEAVY = {"node_modules", ".venv", "venv", ".tox", "build", "dist", ".gradle", "Pods", "DerivedData", "target"}
SPOT_INDEX = {}


def _count_files(root, cap=50000):
    n = 0
    for _d, dirs, files in os.walk(root, followlinks=False):
        n += len(files)
        if n >= cap:
            return cap
    return n


def spotlight_info():
    """Folders full of generated files that Spotlight keeps re-indexing while you code, and how busy Spotlight is."""
    status = _run(["mdutil", "-s", "/"]).strip().splitlines()
    busy = 0.0
    for line in _run(["ps", "-Aceo", "pcpu=,comm="]).splitlines():
        p = line.split(None, 1)
        if len(p) == 2 and p[1].strip().startswith(("mds", "mdworker", "mds_stores")):
            busy += float(p[0])
    found = []
    roots = [HOME / "Desktop", HOME / "Documents", HOME / "Projects", HOME / "Developer", HOME / "code", HOME / "src"]
    for root in roots:
        if not root.is_dir():
            continue
        for d, dirs, _files in os.walk(root, followlinks=False):
            depth = Path(d).relative_to(root).parts
            hit = [x for x in dirs if x in _SPOTLIGHT_HEAVY]
            for x in hit:
                p = os.path.join(d, x)
                found.append({"path": p, "files": _count_files(p)})
            dirs[:] = [x for x in dirs if x not in _SPOTLIGHT_HEAVY and not x.startswith(".") and len(depth) < 6]
            if len(found) >= 200:
                break
    found.sort(key=lambda f: f["files"], reverse=True)
    SPOT_INDEX.clear()
    for f in found:
        f["id"] = uuid.uuid4().hex[:12]
        SPOT_INDEX[f["id"]] = f["path"]
    return {"status": status[-1].strip() if status else "", "cpu": round(busy, 1),
            "folders": found[:60], "total_files": sum(f["files"] for f in found)}


def spotlight_open(folder_id=None):
    """Open Spotlight's privacy list and show the folder in Finder, so it can be dragged in (macOS allows no other way)."""
    subprocess.run(["open", "x-apple.systempreferences:com.apple.Spotlight-Settings.extension"])
    p = SPOT_INDEX.get(folder_id or "")
    if p and os.path.isdir(p):
        subprocess.run(["open", "-R", p])
    return {"ok": True}


# ------------------------------------------------------ startup impact ----

def startup_impact(items):
    """Add how much CPU / memory each login item or background agent uses right now."""
    procs = []
    for line in _run(["ps", "-axo", "pcpu=,rss=,comm="]).splitlines():
        p = line.strip().split(None, 2)
        if len(p) == 3:
            procs.append((float(p[0]), int(p[1]) * 1024, p[2]))

    def usage(match):
        cpu = mem = n = 0
        for c, r, comm in procs:
            if match(comm):
                cpu += c
                mem += r
                n += 1
        return {"cpu": round(cpu, 1), "mem": mem, "running": n > 0}

    for li in items.get("login") or []:
        path = li.get("path") or ""
        li.update(usage(lambda comm, p=path: bool(p) and comm.startswith(p.rstrip("/") + "/")))
    for scope in ("user", "system"):
        for a in items.get(scope, []):
            prog = a.get("program") or ""
            if ".app/" in prog:
                bundle = prog[:prog.find(".app/") + 4]
                a.update(usage(lambda comm, b=bundle: comm.startswith(b + "/")))
            elif prog:
                a.update(usage(lambda comm, p=prog: comm == p))
            else:
                a.update({"cpu": 0, "mem": 0, "running": False})
    for group in [items.get("login") or [], items.get("user", []), items.get("system", [])]:
        for a in group:
            a["heavy"] = a.get("mem", 0) > 300 * 2**20 or a.get("cpu", 0) >= 5
    return items


# ------------------------------------------------ background helpers ------

_VENDORS = (("com.google.", "Google"), ("com.adobe.", "Adobe"), ("us.zoom", "Zoom"), ("zoom.us", "Zoom"),
            ("com.microsoft.", "Microsoft"), ("com.dropbox.", "Dropbox"), ("com.docker.", "Docker"),
            ("com.oracle.", "Oracle"), ("com.spotify.", "Spotify"), ("com.logi", "Logitech"), ("com.cisco.", "Cisco"),
            ("com.teamviewer.", "TeamViewer"), ("com.anydesk", "AnyDesk"), ("com.grammarly.", "Grammarly"),
            ("com.jetbrains.", "JetBrains"), ("homebrew.", "Homebrew"), ("com.github.", "GitHub"), ("com.apple.", "Apple"))


def background_helpers():
    """Launch agents / daemons from other companies (updaters, sync and helper tools) with what they use now."""
    items = startup_impact(startup_items())
    out = []
    for scope in ("user", "system"):
        for a in items.get(scope, []):
            t = (a["label"] + " " + (a.get("program") or "")).lower()
            vendor = next((v for k, v in _VENDORS if a["label"].lower().startswith(k)), None)
            if not vendor:
                parts = a["label"].split(".")
                vendor = parts[1].capitalize() if len(parts) > 2 else a["label"]
            out.append(dict(a, scope=scope, vendor=vendor, editable=scope == "user",
                            updater=any(w in t for w in ("update", "keystone", "autoupdate", "upgrader", "softwareupdate"))))
    out.sort(key=lambda a: (not a.get("running"), -(a.get("mem") or 0), -(a.get("cpu") or 0)))
    return {"helpers": out, "running": sum(1 for a in out if a.get("running")),
            "updaters": sum(1 for a in out if a["updater"])}


# Settings pages Mac Clean may open (it only opens them; you make the change).
SETTINGS_PANES = {
    "login": "x-apple.systempreferences:com.apple.LoginItems-Settings.extension",
    "display": "x-apple.systempreferences:com.apple.Accessibility-Settings.extension?Display",
    "wifi": "x-apple.systempreferences:com.apple.wifi-settings-extension",
    "network": "x-apple.systempreferences:com.apple.Network-Settings.extension",
    "battery": "x-apple.systempreferences:com.apple.Battery-Settings.extension",
    "storage": "x-apple.systempreferences:com.apple.settings.Storage",
}


def open_settings(pane):
    url = SETTINGS_PANES.get(pane)
    if not url:
        return {"ok": False, "error": "unknown page"}
    subprocess.run(["open", url])
    return {"ok": True}


# ----------------------------------------------- browsers & visual tips ---

def _read_json_file(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def browser_memory_saver():
    """Is the browser's own tab-sleeping feature on? Read-only from the browser's settings file."""
    out = []
    asup = HOME / "Library" / "Application Support"
    chromes = (("Google Chrome", asup / "Google" / "Chrome", "chrome://settings/performance"),
               ("Brave", asup / "BraveSoftware" / "Brave-Browser", "brave://settings/system"))
    for name, root, where in chromes:
        ls = _read_json_file(root / "Local State")
        if ls is None:
            continue
        st = ((ls.get("performance_tuning") or {}).get("high_efficiency_mode") or {}).get("state")
        on = None if st is None else st != 0
        out.append({"browser": name, "feature": "Memory Saver", "on": on, "where": where,
                    "note": "Not set: Chrome decides" if on is None else ""})
    edge = asup / "Microsoft Edge"
    ls = _read_json_file(edge / "Local State")
    if ls is not None:
        sleeping = None
        prefs = _read_json_file(edge / "Default" / "Preferences") or {}
        for path in (("browser", "sleeping_tabs", "enabled"), ("sleeping_tabs", "enabled"), ("edge", "sleeping_tabs", "enabled")):
            v = prefs
            for k in path:
                v = v.get(k) if isinstance(v, dict) else None
            if isinstance(v, bool):
                sleeping = v
        out.append({"browser": "Microsoft Edge", "feature": "Sleeping tabs", "on": True if sleeping is None else sleeping,
                    "where": "edge://settings/system", "note": "Edge default: on" if sleeping is None else ""})
        eff = ((ls.get("edge") or {}).get("perf_center") or {}).get("efficiency_mode_toggle")
        if eff is not None:
            out.append({"browser": "Microsoft Edge", "feature": "Efficiency mode", "on": bool(eff),
                        "where": "edge://settings/system", "note": ""})
    return out


def visual_effects():
    def flag(key):
        return _run(["defaults", "read", "com.apple.universalaccess", key]).strip() == "1"
    return {"reduce_transparency": flag("reduceTransparency"), "reduce_motion": flag("reduceMotion")}


_therm_cache = {"t": 0, "v": None}


def thermal_power():
    if _therm_cache["v"] and time.time() - _therm_cache["t"] < 60:
        return _therm_cache["v"]
    therm = _run(["pmset", "-g", "therm"])
    limit = re.search(r"CPU_Speed_Limit\s*=\s*(\d+)", therm)
    warn = re.search(r"(thermal|performance) warning level\s*(?:is|=|:)?\s*(\d+)", therm, re.I)
    low = re.search(r"lowpowermode\s+(\d)", _run(["pmset", "-g"]))
    v = {"speed_limit": int(limit.group(1)) if limit else 100,
         "throttled": bool(limit and int(limit.group(1)) < 100) or bool(warn and int(warn.group(2)) > 0),
         "low_power": bool(low and low.group(1) == "1")}
    _therm_cache.update(t=time.time(), v=v)
    return v


# --------------------------------------------------------- hidden space ---

def _important_free():
    """Free space as Finder counts it (includes purgeable space macOS can clear by itself)."""
    js = ('ObjC.import("Foundation"); var u=$.NSURL.fileURLWithPath("/");'
          'var k=$.NSURLVolumeAvailableCapacityForImportantUsageKey;'
          'var r=u.resourceValuesForKeysError($([k]),null); ObjC.unwrap(r.objectForKey(k))')
    try:
        return int(float(_run(["osascript", "-l", "JavaScript", "-e", js], timeout=15).strip()))
    except ValueError:
        return None


def _snapshots():
    out = []
    for line in _run(["tmutil", "listlocalsnapshots", "/"], timeout=20).splitlines():
        m = re.search(r"(\d{4}-\d{2}-\d{2}-\d{6})", line)
        if m:
            out.append(m.group(1))
    return out


OFFICE = HOME / "Library" / "Group Containers" / "UBF8T346G9.Office"


def hidden_space():
    st = os.statvfs("/")
    free = st.f_bavail * st.f_frsize
    imp = _important_free()
    office = None
    if OFFICE.is_dir():
        parts = [{"name": p.name, "size": du_bytes(p)} for p in _children(OFFICE)]
        parts = sorted([x for x in parts if x["size"] > 0], key=lambda x: -x["size"])
        outlook = next((x["size"] for x in parts if x["name"] == "Outlook"), 0)
        office = {"total": sum(x["size"] for x in parts), "outlook": outlook, "parts": parts[:6]}
    return {"free": free, "finder_free": imp, "purgeable": max(0, (imp or free) - free),
            "snapshots": _snapshots(), "office": office}


def thin_snapshots():
    """Ask Time Machine to remove its local snapshots (backups on the external disk / cloud are not touched)."""
    before = len(_snapshots())
    if not before:
        return {"ok": True, "removed": 0}
    r = subprocess.run(["tmutil", "thinlocalsnapshots", "/", "999999999999", "4"], capture_output=True, text=True, timeout=300)
    err = r.stderr.strip()
    left = len(_snapshots())
    if left and left == before:
        err = _admin_run("/usr/bin/tmutil thinlocalsnapshots / 999999999999 4",
                         "Mac Clean wants to remove Time Machine's local snapshots to free space.")
        left = len(_snapshots())
    return {"ok": left < before, "removed": before - left, "left": left,
            "error": "" if left < before else (err or "macOS kept them").strip()[:200]}


# ------------------------------------------------------------ DNS check ---

_DNS_DOMAINS = ("apple.com", "google.com", "wikipedia.org", "github.com", "microsoft.com", "amazon.com")


def _private_ip(ip):
    return ip.startswith(("10.", "192.168.", "127.", "100.")) or bool(re.match(r"172\.(1[6-9]|2\d|3[01])\.", ip))


def dns_check():
    """How fast each DNS server answers (median of a few common sites). Only on click: it uses the internet."""
    m = re.search(r"nameserver\[0\]\s*:\s*(\S+)", _run(["scutil", "--dns"]))
    current = m.group(1) if m else None
    servers = ([("Your current DNS", current)] if current else []) + [("Cloudflare", "1.1.1.1"), ("Google", "8.8.8.8")]
    res = []
    for label, ip in servers:
        times = []
        for d in _DNS_DOMAINS:
            out = _run(["dig", f"@{ip}", d, "+tries=1", "+time=2", "+noall", "+stats"], timeout=5)
            q = re.search(r"Query time:\s*(\d+)", out)
            if q:
                times.append(int(q.group(1)))
        times.sort()
        res.append({"label": label, "ip": ip, "ms": times[len(times) // 2] if times else None,
                    "answered": len(times), "asked": len(_DNS_DOMAINS)})
    cur = res[0] if current else None
    best = min((r for r in res if r["ms"] is not None), key=lambda r: r["ms"], default=None)
    company = bool(current and _private_ip(current))
    advice = ""
    if company:
        advice = ("Your DNS is a private address: a company network, VPN or your router. On a work network keep it, "
                  "company sites only work through it.")
    elif cur and best and cur["ms"] is not None and best is not cur and cur["ms"] - best["ms"] >= 15:
        advice = (f"{best['label']} ({best['ip']}) answered {cur['ms'] - best['ms']} ms faster. To switch: System Settings → "
                  f"Wi-Fi → Details → DNS → + {best['ip']}. Only on your own network.")
    elif cur and cur["ms"] is None:
        advice = "Your current DNS did not answer. Try turning Wi-Fi off and on, or restart the router."
    else:
        advice = "Your DNS is already fast. Changing it would not help."
    return {"servers": res, "current": current, "company": company, "advice": advice, "time": time.time()}


# --------------------------------------------------------- Wi-Fi log ------

WIFI_LOG = DATA_DIR / "wifi_log.json"


def _wifi_device():
    m = re.search(r"Hardware Port: Wi-Fi\nDevice: (\S+)", _run(["networksetup", "-listallhardwareports"]))
    return m.group(1) if m else "en0"


def record_wifi():
    if _default_interface() != _wifi_device():
        return
    w = wifi_info()
    if not w.get("connected") or w.get("signal") is None:
        return
    log = load_json(WIFI_LOG, [])
    log.append({"t": int(time.time()), "s": w["signal"], "n": w.get("noise"), "b": w.get("band"), "r": w.get("rate")})
    cutoff = time.time() - 7 * 86400
    save_json(WIFI_LOG, [x for x in log if x["t"] >= cutoff])


def wifi_log():
    log = load_json(WIFI_LOG, [])
    sig = [x["s"] for x in log]
    weak = [x for x in log if x["s"] < -70]
    return {"points": log[-2016:], "avg": round(sum(sig) / len(sig)) if sig else None,
            "min": min(sig) if sig else None, "weak_pct": round(100 * len(weak) / len(log)) if log else 0}


def saved_networks():
    dev = _wifi_device()
    names = [l.strip() for l in _run(["networksetup", "-listpreferredwirelessnetworks", dev]).splitlines()[1:] if l.strip()]
    return {"device": dev, "networks": names}


def forget_network(name):
    sv = saved_networks()
    if name not in sv["networks"]:
        return {"ok": False, "error": "Not in the saved list, refresh"}
    err = _admin_run(f"/usr/sbin/networksetup -removepreferredwirelessnetwork {shlex.quote(sv['device'])} {shlex.quote(name)}",
                     "Mac Clean wants to forget a saved Wi-Fi network.")
    ok = name not in saved_networks()["networks"]
    return {"ok": ok, "error": "" if ok else (err or "Cancelled").strip()[:200]}


# --------------------------------------------------------- health score ---

def health_score(mem=None, up=None):
    """0-100. Cheap: uses only live stats and the last scan results already in memory (never scans by itself)."""
    mem = mem or memory_stats()
    up = uptime_seconds() if up is None else up
    d = disk_stats()
    parts = []
    free_pct = 100 * d["free"] / d["total"] if d.get("total") else 100
    if free_pct < 10:
        parts.append((30, f"Disk almost full ({free_pct:.0f}% free)"))
    elif free_pct < 20:
        parts.append((15, f"Disk getting full ({free_pct:.0f}% free)"))
    swap = mem["swap_used"] / mem["swap_total"] if mem.get("swap_total") else 0
    if swap >= 0.8:
        parts.append((20, f"Swap {swap * 100:.0f}% full"))
    elif swap >= 0.5:
        parts.append((10, f"Swap {swap * 100:.0f}% full"))
    if (up or 0) >= 7 * 86400:
        parts.append((10, f"On for {int(up // 86400)} days"))
    with _scan_lock:
        cleanable = sum(sum(i["size"] for i in SCAN.get(c, {}).get("items", []) if i.get("selected") and not i.get("risky"))
                        for c in ("caches", "logs", "dev"))
    if cleanable >= 5e9:
        parts.append((10, f"{cleanable / 1e9:.1f} GB safe to clean"))
    if thermal_power()["throttled"]:
        parts.append((10, "Running hot (slowed down)"))
    score = max(0, 100 - sum(p for p, _ in parts))
    return {"score": score, "issues": [t for _, t in parts], "cleanable": cleanable}


def weekly_check():
    """Scan only (nothing is removed), then one notification with the score and what can be cleaned."""
    for cat in ("caches", "logs", "dev"):
        run_scan(cat, {})
    h = health_score()
    msg = f"Health {h['score']}/100."
    if h["cleanable"] >= 1e8:
        msg += f" {h['cleanable'] / 1e9:.1f} GB safe to clean in Quick Scan."
    if h["issues"]:
        msg += " " + "; ".join(h["issues"][:2]) + "."
    return msg


# ------------------------------------------------------------------- http ---

class Handler(BaseHTTPRequestHandler):
    server_version = "MacCleanLocal"

    def log_message(self, *_a):
        pass

    def _host_ok(self):
        return self.headers.get("Host", "") in (f"127.0.0.1:{PORT}", f"localhost:{PORT}")

    def _send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:")
        self.end_headers()
        self.wfile.write(data)

    def _api_ok(self):
        return self._host_ok() and secrets.compare_digest(self.headers.get("X-Token", ""), TOKEN)

    def do_GET(self):
        if not self._host_ok():
            return self._send(403, {"error": "bad host"})
        url = urlparse(self.path)
        pages = {"/": "index.html", "/index.html": "index.html", "/widget": "widget.html"}
        if url.path in pages:
            html = (WEB_DIR / pages[url.path]).read_text().replace("__TOKEN__", TOKEN)
            return self._send(200, html.encode(), "text/html; charset=utf-8")
        if url.path in ("/app.js", "/style.css", "/widget.js", "/widget.css"):
            ctype = "text/javascript" if url.path.endswith(".js") else "text/css"
            return self._send(200, (WEB_DIR / url.path[1:]).read_bytes(), ctype + "; charset=utf-8")
        if not url.path.startswith("/api/"):
            return self._send(404, {"error": "not found"})
        if not self._api_ok():
            return self._send(403, {"error": "bad token"})
        q = parse_qs(url.query)
        arg = lambda k, d="": q.get(k, [d])[0]
        try:
            return self._get(url.path, q, arg)
        except ValueError as e:
            return self._send(400, {"error": str(e)})

    def _get(self, path, q, arg):
        if path == "/api/stats":
            return self._send(200, all_stats())
        if path == "/api/scan":
            cat = arg("cat")
            if cat not in CATEGORIES:
                raise ValueError("unknown category")
            if arg("start", "0") == "1":
                threading.Thread(target=run_scan, args=(cat, q), daemon=True).start()
                time.sleep(0.05)
            with _scan_lock:
                return self._send(200, SCAN.get(cat, {"status": "idle", "items": [], "total": 0}))
        if path == "/api/history":
            return self._send(200, list(reversed(load_history())))
        if path == "/api/trash":
            return self._send(200, trash_info(want_count=arg("count") == "1"))
        if path == "/api/apps/memory":
            return self._send(200, app_memory())
        if path == "/api/apps/installed":
            start_job("apps", installed_apps, force=arg("start") == "1", max_age=600)
            return self._send(200, job_state("apps"))
        if path == "/api/apps/leftovers":
            return self._send(200, leftovers(arg("id")))
        if path == "/api/startup":
            return self._send(200, startup_impact(startup_items()))
        if path == "/api/network":
            return self._send(200, network_info())
        if path == "/api/network/usage":
            return self._send(200, network_usage())
        if path == "/api/speedtest":
            return self._send(200, job_state("speedtest"))
        if path == "/api/hogs":
            return self._send(200, hogs())
        if path == "/api/helpers":
            start_job("helpers", background_helpers, force=arg("start") == "1", max_age=60)
            return self._send(200, job_state("helpers"))
        if path == "/api/tips":
            return self._send(200, {"browsers": browser_memory_saver(), "visual": visual_effects(), "thermal": thermal_power()})
        if path == "/api/hidden-space":
            start_job("hiddenspace", hidden_space, force=arg("start") == "1", max_age=600)
            return self._send(200, job_state("hiddenspace"))
        if path == "/api/dns":
            return self._send(200, job_state("dns"))
        if path == "/api/wifi/log":
            return self._send(200, wifi_log())
        if path == "/api/wifi/saved":
            return self._send(200, saved_networks())
        if path == "/api/score":
            return self._send(200, health_score())
        if path == "/api/spotlight":
            start_job("spotlight", spotlight_info, force=arg("start") == "1", max_age=300)
            return self._send(200, job_state("spotlight"))
        if path == "/api/lens":
            p = lens_path(arg("path"))
            start_job("lens:" + str(p), lambda: lens_scan(p), force=arg("start") == "1", max_age=900)
            return self._send(200, dict(job_state("lens:" + str(p)), path=str(p)))
        if path == "/api/disk-history":
            return self._send(200, load_json(DISK_HISTORY_FILE, []))
        if path == "/api/settings":
            return self._send(200, load_settings())
        if path == "/api/health":
            start_job("health", health_info, force=arg("start") == "1", max_age=60)
            return self._send(200, job_state("health"))
        return self._send(404, {"error": "not found"})

    def do_POST(self):
        if not self._api_ok():
            return self._send(403, {"error": "forbidden"})
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0) or 0)) or b"{}")
        except ValueError:
            return self._send(400, {"error": "bad json"})
        path = urlparse(self.path).path
        if path == "/api/clean":
            ids = body.get("ids", [])
            if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
                return self._send(400, {"error": "ids must be a list"})
            return self._send(200, clean(ids))
        if path == "/api/reveal":
            with _scan_lock:
                p = ITEM_INDEX.get(body.get("id", ""))
            if p and os.path.lexists(p):
                subprocess.run(["open", "-R", p])
            return self._send(200, {"ok": bool(p)})
        if path == "/api/speedtest":
            start_job("speedtest", speed_test, force=True)   # only on click: this one uses the internet
            return self._send(200, job_state("speedtest"))
        if path == "/api/dns":
            start_job("dns", dns_check, force=True)   # only on click: this one uses the internet
            return self._send(200, job_state("dns"))
        if path == "/api/settings/open":
            return self._send(200, open_settings(str(body.get("pane", ""))))
        if path == "/api/snapshots/thin":
            if body.get("confirm") is not True:
                return self._send(400, {"error": "confirm required"})
            return self._send(200, thin_snapshots())
        if path == "/api/wifi/forget":
            if body.get("confirm") is not True or not isinstance(body.get("name"), str):
                return self._send(400, {"error": "confirm and name required"})
            return self._send(200, forget_network(body["name"]))
        if path == "/api/spotlight/open":
            return self._send(200, spotlight_open(str(body.get("id", ""))))
        if path == "/api/restart":
            if body.get("confirm") is not True:
                return self._send(400, {"error": "confirm required"})
            return self._send(200, restart_mac())
        if path == "/api/trash/open":
            _run(["osascript", "-e", 'tell application "Finder"\nopen trash\nactivate\nend tell'], timeout=15)
            return self._send(200, {"ok": True})
        if path == "/api/trash/empty":
            if body.get("confirm") is not True:
                return self._send(400, {"error": "confirm required"})
            # Default: only what Mac Clean put there. The whole Trash only when the page asks for it explicitly.
            return self._send(200, empty_trash() if body.get("all") is True else empty_ours())
        if path == "/api/apps/quit":
            return self._send(200, quit_app(str(body.get("id", ""))))
        if path == "/api/startup/toggle":
            return self._send(200, toggle_agent(str(body.get("id", "")), bool(body.get("enable"))))
        if path == "/api/startup/remove-login":
            return self._send(200, remove_login_item(str(body.get("id", ""))))
        if path == "/api/settings":
            kw = {}
            if "autoclean" in body:
                kw["autoclean"] = bool(body["autoclean"])
            if body.get("autoclean_days") in (1, 7, 14, 30):
                kw["autoclean_days"] = body["autoclean_days"]
            for k in ("alert_cpu", "alert_restart", "alert_weekly"):
                if k in body:
                    kw[k] = bool(body[k])
            return self._send(200, update_settings(**kw))
        if path == "/api/restore":
            p = body.get("path")
            try:
                return self._send(200, restore(float(body.get("time", 0)), p if isinstance(p, str) else None))
            except (ValueError, TypeError) as e:
                return self._send(400, {"error": str(e)})
        if path == "/api/autoclean/run":
            return self._send(200, autoclean_run())
        return self._send(404, {"error": "not found"})


def main():
    if not os.path.exists(TRASH_BIN):
        raise SystemExit("/usr/bin/trash not found (needs macOS 15 or later).")
    tighten_data_permissions()
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    threading.Thread(target=background_loop, daemon=True).start()
    url = f"http://127.0.0.1:{PORT}/"
    print(f"Mac Clean Local running at {url}  (Ctrl+C to stop)")
    if os.environ.get("MAC_CLEAN_NO_BROWSER") != "1":
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
