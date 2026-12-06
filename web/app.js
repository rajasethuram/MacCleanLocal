"use strict";

const TOKEN = document.querySelector('meta[name="api-token"]').content;
const $ = (s) => document.querySelector(s);
const CATS = {
  caches:    { title: "User Caches", desc: "App caches in ~/Library/Caches. Apps rebuild them; quit an app before cleaning its cache. Apple caches are listed but not pre-selected." },
  logs:      { title: "Logs", desc: "Log files in ~/Library/Logs." },
  dev:       { title: "Developer Caches", desc: "npm, pip, Homebrew, Xcode, VS Code / Cursor caches, and Playwright browser versions none of your projects use any more (versions in use are never listed)." },
  envs:      { title: "Old Project Envs", desc: "Python venvs and node_modules in projects on Desktop/Documents. Protected folders are never listed. Nothing pre-selected: pick the projects you no longer use." },
  downloads: { title: "Old Downloads", desc: "Items in ~/Downloads you have not opened for a while (oldest first), with when you last opened each one. Nothing pre-selected." },
  large:     { title: "Large Files", desc: "Big files anywhere in your home folder (Library skipped). Nothing pre-selected." },
  hidden:    { title: "Hidden Space", desc: "Big things most cleaners miss: iPhone/iPad backups, Xcode device files and simulators, Android emulators and the Docker disk image. Nothing pre-selected: each note says what it is and how old it is." },
  dups:      { title: "Duplicates", desc: "Identical files (same content, checked with SHA-256) over 1 MB in Downloads, Documents and Desktop. The oldest copy of each group is kept; the other copies are pre-selected." },
};
const SMART_CATS = ["caches", "logs", "dev", "envs", "downloads"];
const PAGES = ["dashboard", "smart", "category", "trash", "speed", "network", "memory", "startup", "health", "uninstall", "lens", "history", "settings"];

const state = { view: "dashboard", cat: null, scans: {}, selected: {}, stats: null, trash: null, lensPath: null, apps: null };

/* ---------- helpers ---------- */
async function api(path, opts = {}) {
  const res = await fetch(path, {
    ...opts,
    headers: { "X-Token": TOKEN, "Content-Type": "application/json", ...(opts.headers || {}) },
  });
  if (res.status === 403) { location.reload(); throw new Error("Server restarted, reloading"); }  // new token
  if (!res.ok) {
    let msg = `${res.status}`;
    try { msg = (await res.json()).error || msg; } catch (e) { /* not json */ }
    throw new Error(msg);
  }
  return res.json();
}
const post = (path, body) => api(path, { method: "POST", body: JSON.stringify(body || {}) });
function fmtBytes(b) {
  if (b == null) return "–";
  const u = ["B", "KB", "MB", "GB", "TB"];
  let i = 0;
  while (b >= 1024 && i < u.length - 1) { b /= 1024; i++; }
  return `${b.toFixed(b >= 100 || i === 0 ? 0 : 1)} ${u[i]}`;
}
function fmtUptime(s) {
  if (s == null) return "–";
  const d = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600), m = Math.floor((s % 3600) / 60);
  return d ? `${d}d ${h}h` : `${h}h ${m}m`;
}
const fmtDate = (t) => new Date(t * 1000).toLocaleString();
const ago = (d) => (d < 1 ? "today" : d < 60 ? `${d} day${d === 1 ? "" : "s"} ago` : d < 730 ? `${Math.floor(d / 30)} months ago` : `${Math.floor(d / 365)} years ago`);
const sleep = (ms) => new Promise((ok) => setTimeout(ok, ms));
function el(tag, attrs = {}, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") n.className = v;
    else if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
    else if (v !== false && v != null) n.setAttribute(k, v === true ? "" : v);
  }
  for (const k of kids.flat()) if (k != null) n.append(k.nodeType ? k : String(k));
  return n;
}
const spinner = (text) => el("div", { class: "empty" }, el("span", { class: "spinner" }), text);
function toast(msg, ms = 4000) {
  const t = $("#toast");
  t.textContent = msg;
  t.hidden = false;
  clearTimeout(toast._t);
  toast._t = setTimeout(() => (t.hidden = true), ms);
}
function ring(pct, color, label) {
  const r = 46, c = 2 * Math.PI * r, v = Math.max(0, Math.min(100, pct || 0));
  return `<svg viewBox="0 0 110 110" role="img" aria-label="${label}">
    <circle cx="55" cy="55" r="${r}" fill="none" stroke="var(--track)" stroke-width="9"/>
    <circle cx="55" cy="55" r="${r}" fill="none" stroke="${color}" stroke-width="9" stroke-linecap="round"
      stroke-dasharray="${(c * v) / 100} ${c}" transform="rotate(-90 55 55)" style="transition:stroke-dasharray .6s"/>
    <text x="55" y="62" text-anchor="middle">${pct == null ? "–" : Math.round(pct) + "%"}</text></svg>`;
}
const levelColor = (p, warn = 70, bad = 88) => (p >= bad ? "var(--bad)" : p >= warn ? "var(--warn)" : "var(--good)");
// Two-click confirm on a button: first click arms it, second click within 4 s runs the action.
function armed(btn, label, action) {
  btn.addEventListener("click", async (e) => {
    e.preventDefault();
    if (!btn.dataset.armed) {
      btn.dataset.armed = "1";
      const old = btn.textContent;
      btn.textContent = label;
      btn.classList.add("danger");
      setTimeout(() => { if (btn.dataset.armed) { delete btn.dataset.armed; btn.textContent = old; btn.classList.remove("danger"); } }, 4000);
      return;
    }
    delete btn.dataset.armed;
    btn.disabled = true;
    try { await action(); } finally { btn.disabled = false; }
  });
}

/* ---------- modal ---------- */
let modalResolve = null;
function confirmBox({ title, body, list = [], ok = "Move to Trash", danger = false }) {
  $("#modal-title").textContent = title;
  $("#modal-body").textContent = body;
  const ul = $("#modal-list");
  ul.innerHTML = "";
  for (const t of list.slice(0, 200)) ul.append(el("li", {}, t));
  if (list.length > 200) ul.append(el("li", {}, `…and ${list.length - 200} more`));
  const okBtn = $("#modal-ok");
  okBtn.textContent = ok;
  okBtn.classList.toggle("danger", danger);
  okBtn.classList.toggle("primary", !danger);
  $("#modal").hidden = false;
  okBtn.focus();
  return new Promise((res) => (modalResolve = res));
}
function closeModal(v) { $("#modal").hidden = true; if (modalResolve) { modalResolve(v); modalResolve = null; } }
$("#modal-cancel").addEventListener("click", () => closeModal(false));
$("#modal-ok").addEventListener("click", () => closeModal(true));
$("#modal").addEventListener("click", (e) => { if (e.target.id === "modal") closeModal(false); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !$("#modal").hidden) closeModal(false); });

/* ---------- navigation ---------- */
function show(view) {
  state.view = view;
  document.querySelectorAll("#nav button").forEach((b) => b.classList.toggle("active", b.dataset.view === view));
  const isCat = view in CATS;
  for (const v of PAGES) $(`#view-${v}`).hidden = !(v === view || (v === "category" && isCat));
  if (isCat) openCategory(view);
  if (view !== "network") clearInterval(state.netTimer);
  ({ trash: loadTrash, speed: loadSpeed, network: loadNetwork, memory: loadMemory, startup: loadStartup, health: () => loadHealth(false), uninstall: loadApps, lens: () => { loadLens(state.lensPath); loadHiddenSpace(false); },
     history: loadHistory, settings: loadSettings, dashboard: loadDiskChart })[view]?.();
  if (view === "dashboard" && state.stats) renderStats(state.stats);
  updateBar();
  window.scrollTo(0, 0);
}
document.querySelectorAll("#nav button").forEach((b) => b.addEventListener("click", () => show(b.dataset.view)));

/* ---------- dashboard ---------- */
async function refreshStats() {
  try {
    const s = await api("/api/stats");
    state.stats = s;
    if (state.view === "dashboard") renderStats(s);
    if (state.view === "memory") renderMemStrip(s);
  } catch (e) { /* server stopped */ }
}
function renderStats(s) {
  const m = s.memory, d = s.disk, b = s.battery;
  $("#g-cpu .ring").innerHTML = ring(s.cpu, levelColor(s.cpu ?? 0), "CPU");
  $("#g-cpu .g-sub").textContent = `${s.cores} cores`;
  $("#g-mem .ring").innerHTML = ring(m.percent, levelColor(m.percent ?? 0, 75, 90), "Memory");
  $("#g-mem .g-sub").textContent = `${fmtBytes(m.used)} of ${fmtBytes(m.total)}`;
  $("#g-disk .ring").innerHTML = ring(d.percent, levelColor(d.percent, 80, 90), "Disk");
  $("#g-disk .g-sub").textContent = `${fmtBytes(d.free)} free`;
  if (b) {
    $("#g-batt .ring").innerHTML = ring(b.percent, b.percent <= 20 ? "var(--bad)" : "var(--good)", "Battery");
    $("#g-batt .g-sub").textContent = `${b.state}${b.source ? " · " + b.source : ""}`;
  } else {
    $("#g-batt .ring").innerHTML = ring(null, "var(--good)", "Battery");
    $("#g-batt .g-sub").textContent = "No battery";
  }
  $("#strip").innerHTML = "";
  $("#strip").append(
    el("span", {}, el("b", {}, "↓"), `${fmtBytes(s.network.down)}/s`),
    el("span", {}, el("b", {}, "↑"), `${fmtBytes(s.network.up)}/s`),
    el("span", {}, el("b", {}, "Uptime"), fmtUptime(s.uptime)),
    el("span", {}, el("b", {}, "Swap"), `${fmtBytes(m.swap_used)} of ${fmtBytes(m.swap_total)}`),
    el("span", {}, el("b", {}, "Compressed"), fmtBytes(m.compressed)),
    el("span", {}, el("b", {}, "Wired"), fmtBytes(m.wired)),
    s.score ? el("span", { title: s.score.issues.join(" · ") || "No issues" }, el("b", {}, "Health"),
      el("strong", { style: `color:var(--${s.score.score >= 80 ? "good" : s.score.score >= 60 ? "warn" : "bad"})` }, `${s.score.score}/100`)) : null,
  );
  const tb = $("#procs");
  tb.innerHTML = "";
  for (const p of s.processes) tb.append(el("tr", {}, el("td", {}, p.name), el("td", {}, `${p.cpu.toFixed(1)}%`), el("td", {}, fmtBytes(p.mem))));
  renderRecs(s);
}
function renderRecs(s) {
  const recs = [];
  const d = s.disk, m = s.memory;
  const freePct = (100 * d.free) / d.total;
  const t = state.trash;
  if (t && t.moved_by_us > 1024 ** 3) recs.push({ lvl: "warn", t: `${fmtBytes(t.moved_by_us)} waiting in the Trash`, b: "Cleaned items only free space once the Trash is emptied.", go: "trash", btn: "Review" });
  if (freePct < 15) recs.push({ lvl: "bad", t: `Disk is ${d.percent}% full`, b: `Only ${fmtBytes(d.free)} free. macOS slows down below ~10–15% free.`, go: "smart", btn: "Free Up Space" });
  if (m.swap_total && m.swap_used / m.swap_total > 0.7) recs.push({ lvl: "warn", t: `Swap is ${fmtBytes(m.swap_used)}`, b: "Memory is under pressure. Quit heavy apps or restart.", go: "memory", btn: "Free Memory" });
  if (s.restart?.advise) recs.push({ lvl: "bad", t: "Restart to speed up", b: `Your Mac is ${s.restart.reason}. A restart clears memory and swap.`, go: "speed", btn: "Speed Up" });
  const caches = state.scans.caches;
  if (caches && caches.total > 2 * 1024 ** 3) recs.push({ lvl: "warn", t: `User caches are ${fmtBytes(caches.total)}`, b: "Clean app caches you don't need.", go: "caches", btn: "Review" });
  if (!state.scans.caches) recs.push({ lvl: "good", t: "Run Quick Scan", b: "See how much space caches, logs and old files take.", go: "smart", btn: "Open" });
  if (!recs.length) recs.push({ lvl: "good", t: "All good", b: "Nothing needs attention right now." });
  const box = $("#recs");
  box.innerHTML = "";
  for (const r of recs) {
    box.append(el("div", { class: `rec ${r.lvl}` },
      el("div", {}, el("div", { class: "rec-title" }, r.t), el("div", { class: "rec-body" }, r.b)),
      r.go ? el("button", { class: "btn small", onclick: () => show(r.go) }, r.btn) : null));
  }
}
async function loadDiskChart() {
  const box = $("#disk-chart");
  let pts;
  try { pts = await api("/api/disk-history"); } catch (e) { return; }
  const cutoff = Date.now() / 1000 - 30 * 86400;
  pts = pts.filter((p) => p.t >= cutoff);
  if (pts.length < 2) { box.innerHTML = '<div class="muted">Recording… a point is saved every hour while Mac Clean runs. The chart appears after the second point.</div>'; return; }
  const W = 760, H = 180, P = 34;
  const t0 = pts[0].t, t1 = pts[pts.length - 1].t;
  const gb = pts.map((p) => p.free / 1024 ** 3);
  const lo = Math.max(0, Math.floor(Math.min(...gb) - 2)), hi = Math.ceil(Math.max(...gb) + 2);
  const x = (t) => P + ((t - t0) / Math.max(1, t1 - t0)) * (W - P - 10);
  const y = (v) => H - 22 - ((v - lo) / Math.max(1, hi - lo)) * (H - 40);
  const line = pts.map((p, i) => `${x(p.t).toFixed(1)},${y(gb[i]).toFixed(1)}`).join(" ");
  const area = `${x(t0)},${H - 22} ${line} ${x(t1)},${H - 22}`;
  const last = gb[gb.length - 1];
  const day = (t) => new Date(t * 1000).toLocaleDateString(undefined, { month: "short", day: "numeric" });
  box.innerHTML = `<svg viewBox="0 0 ${W} ${H}" class="chart-svg" role="img" aria-label="Free disk space over time">
    <line x1="${P}" y1="${y(hi)}" x2="${W - 10}" y2="${y(hi)}" class="grid"/><line x1="${P}" y1="${y(lo)}" x2="${W - 10}" y2="${y(lo)}" class="grid"/>
    <text x="${P - 6}" y="${y(hi) + 4}" text-anchor="end" class="axis">${hi} GB</text><text x="${P - 6}" y="${y(lo) + 4}" text-anchor="end" class="axis">${lo} GB</text>
    <polygon points="${area}" class="area"/><polyline points="${line}" class="line"/>
    <circle cx="${x(t1)}" cy="${y(last)}" r="4" class="dot"/>
    <text x="${x(t1) - 8}" y="${y(last) - 10}" text-anchor="end" class="label">${last.toFixed(1)} GB free</text>
    <text x="${P}" y="${H - 4}" class="axis">${day(t0)}</text><text x="${W - 10}" y="${H - 4}" text-anchor="end" class="axis">${day(t1)}</text></svg>`;
}

/* ---------- scanning ---------- */
function scanParams(cat) {
  if (cat === "downloads") return `&days=${encodeURIComponent($("#days").value || 60)}`;
  if (cat === "large") return `&min_mb=${encodeURIComponent($("#minmb").value || 500)}`;
  return "";
}
async function scan(cat) {
  let r = await api(`/api/scan?cat=${cat}&start=1${scanParams(cat)}`);
  state.scans[cat] = r;
  render(cat);
  while (r.status === "scanning") {
    await sleep(800);
    r = await api(`/api/scan?cat=${cat}`);
    state.scans[cat] = r;
  }
  for (const it of r.items || []) if (!(it.id in state.selected)) state.selected[it.id] = it.selected;
  render(cat);
  return r;
}
function render(cat) {
  updatePills();
  if (state.view === cat) renderCategory(cat);
  if (state.view === "smart") renderSmart();
  if (state.view === "dashboard" && state.stats) renderRecs(state.stats);
  updateBar();
}
function updatePills() {
  for (const [cat, s] of Object.entries(state.scans)) {
    const p = document.querySelector(`[data-pill="${cat}"]`);
    if (p) p.textContent = s.status === "scanning" ? "…" : s.status === "done" ? fmtBytes(s.total) : "";
  }
}
const selectedIn = (cat) => (state.scans[cat]?.items || []).filter((i) => state.selected[i.id]);

/* ---------- category view ---------- */
function openCategory(cat) {
  state.cat = cat;
  $("#cat-title").textContent = CATS[cat].title;
  $("#cat-desc").textContent = CATS[cat].desc;
  $("#opt-days").hidden = cat !== "downloads";
  $("#opt-mb").hidden = cat !== "large";
  if (!state.scans[cat]) scan(cat);
  else renderCategory(cat);
}
function itemRow(it, onToggle) {
  const cb = el("input", { type: "checkbox", "aria-label": `Select ${it.name}` });
  cb.checked = !!state.selected[it.id];
  cb.addEventListener("change", () => { state.selected[it.id] = cb.checked; onToggle(); });
  return el("label", { class: "row-item" + (it.keep ? " keep" : "") },
    cb,
    el("div", {}, el("div", { class: "row-name" }, it.name, it.risky ? el("span", { class: "tag" }, "check first") : null),
      el("div", { class: "row-path" }, it.path),
      it.note ? el("div", { class: "row-note" }, it.note) : null),
    el("button", { class: "btn small", type: "button", title: "Show in Finder", onclick: (e) => { e.preventDefault(); post("/api/reveal", { id: it.id }); } }, "Show"),
    el("div", { class: "row-size" }, fmtBytes(it.size)));
}
function renderCategory(cat) {
  const s = state.scans[cat];
  const list = $("#cat-list");
  list.innerHTML = "";
  if (!s || s.status === "scanning") {
    $("#cat-summary").innerHTML = "";
    list.append(spinner(cat === "large" || cat === "dups" ? "Scanning your files (up to 1–2 minutes)…" : cat === "dev" ? "Scanning (checking which Playwright versions your projects use)…" : "Scanning…"));
    return;
  }
  if (s.status === "error") { list.append(el("div", { class: "empty" }, `Scan failed: ${s.error}`)); return; }
  const what = cat === "dups" ? "reclaimable" : "total";
  for (const n of s.notes || []) list.append(el("div", { class: "rec warn" }, el("div", {}, el("div", { class: "rec-body" }, n))));
  $("#cat-summary").textContent = `${s.items.length} items · ${fmtBytes(s.total)} ${what} · ${fmtBytes(selectedIn(cat).reduce((a, i) => a + i.size, 0))} selected`;
  if (!s.items.length) { list.append(el("div", { class: "empty" }, "Nothing found. 🎉")); return; }
  let group = null;
  for (const it of s.items) {
    if (cat === "dups" && it.group !== group) {
      group = it.group;
      const n = s.items.filter((i) => i.group === group).length;
      list.append(el("div", { class: "group-head" }, `${n} identical copies · ${fmtBytes(it.size)} each`));
    }
    list.append(itemRow(it, () => { renderCategory(cat); updateBar(); }));
  }
}
$("#cat-rescan").addEventListener("click", () => state.cat && scan(state.cat));
$("#sel-all").addEventListener("click", () => {
  for (const i of state.scans[state.cat]?.items || []) state.selected[i.id] = !i.risky && !i.keep;
  renderCategory(state.cat); updateBar();
  toast("Selected everything except items marked “check first” and kept copies. Tick those one by one if you really want them.");
});
$("#sel-none").addEventListener("click", () => { for (const i of state.scans[state.cat]?.items || []) state.selected[i.id] = false; renderCategory(state.cat); updateBar(); });

/* ---------- quick scan ---------- */
$("#smart-btn").addEventListener("click", async () => {
  const btn = $("#smart-btn");
  btn.classList.add("busy"); btn.disabled = true;
  btn.querySelector(".scan-label").textContent = "Scanning";
  await Promise.all(SMART_CATS.map((c) => scan(c).catch(() => null)));
  btn.classList.remove("busy"); btn.disabled = false;
  btn.querySelector(".scan-label").textContent = "Rescan";
  renderSmart();
});
function renderSmart() {
  const grid = $("#smart-results");
  grid.innerHTML = "";
  let allDone = true, selTotal = 0;
  for (const c of SMART_CATS) {
    const s = state.scans[c];
    if (!s) { allDone = false; continue; }
    const sel = selectedIn(c).reduce((a, i) => a + i.size, 0);
    selTotal += sel;
    if (s.status === "scanning") allDone = false;
    grid.append(el("div", { class: "card smart-card", onclick: () => show(c) },
      el("h3", {}, CATS[c].title),
      s.status === "scanning" ? el("div", {}, el("span", { class: "spinner" }), "Scanning…")
        : el("div", {}, el("div", { class: "big" }, fmtBytes(s.total)),
          el("div", { class: "sel" }, sel ? `${fmtBytes(sel)} selected` : "Nothing selected"),
          el("div", { class: "muted" }, `${s.items.length} items · click to review`))));
  }
  $("#smart-actions").hidden = !allDone || !Object.keys(state.scans).length;
  $("#smart-selected").textContent = fmtBytes(selTotal);
}
$("#smart-clean").addEventListener("click", () => cleanItems(SMART_CATS.flatMap(selectedIn)));

/* ---------- bottom bar + clean ---------- */
function updateBar() {
  const inCat = state.view in CATS;
  const items = inCat ? selectedIn(state.view) : [];
  $("#bar").hidden = !inCat || !items.length;
  $("#bar-count").textContent = `${items.length} item${items.length === 1 ? "" : "s"}`;
  $("#bar-size").textContent = fmtBytes(items.reduce((a, i) => a + i.size, 0));
}
$("#bar-clean").addEventListener("click", () => cleanItems(selectedIn(state.view)));

async function cleanItems(items, after) {
  if (!items.length) { toast("Nothing selected."); return null; }
  const total = items.reduce((a, i) => a + (i.size || 0), 0);
  const risky = items.filter((i) => i.risky).length;
  const ok = await confirmBox({
    title: `Move ${items.length} item${items.length === 1 ? "" : "s"} to Trash?`,
    body: `Frees about ${fmtBytes(total)} once you empty the Trash. You can drag items back from the Trash until then.` +
      (risky ? ` ${risky} of them are marked “check first”.` : ""),
    list: items.map((i) => `${i.path}  (${fmtBytes(i.size)})`),
  });
  if (!ok) return null;
  toast("Moving to Trash…", 60000);
  try {
    const r = await post("/api/clean", { ids: items.map((i) => i.id) });
    const gone = new Set(r.moved.map((m) => m.id));
    for (const s of Object.values(state.scans)) {
      if (!s.items) continue;
      s.items = s.items.filter((i) => !gone.has(i.id));
      s.total = s.items.reduce((a, i) => a + (i.keep ? 0 : i.size), 0);
    }
    let msg = `Moved ${r.moved.length} item${r.moved.length === 1 ? "" : "s"} to Trash · ${fmtBytes(r.freed)}. Empty the Trash to free the space.`;
    if (r.failed.length) msg += ` ${r.failed.length} skipped (e.g. ${r.failed[0].error}).`;
    toast(msg, 8000);
    updatePills();
    if (state.view in CATS) renderCategory(state.view);
    if (state.view === "smart") renderSmart();
    updateBar();
    refreshTrash();
    if (after) after(r);
    return r;
  } catch (e) {
    toast(`Clean failed: ${e.message}`);
    return null;
  }
}

/* ---------- trash ---------- */
async function refreshTrash(withCount) {
  try {
    state.trash = await api(withCount ? "/api/trash?count=1" : "/api/trash");
    $("#pill-trash").textContent = state.trash.moved_by_us ? fmtBytes(state.trash.moved_by_us) : "";
  } catch (e) { /* ignore */ }
  return state.trash;
}
async function loadTrash() {
  let t = await refreshTrash(true);
  if (t && t.count == null) { await sleep(1500); t = await refreshTrash(true); }  // Finder count arrives in the background
  $("#trash-count").textContent = t?.count ?? "–";
  $("#trash-ours").textContent = fmtBytes(t?.moved_by_us || 0);
  $("#trash-free").textContent = state.stats ? fmtBytes(state.stats.disk.free) : "–";
}
$("#trash-open").addEventListener("click", () => post("/api/trash/open"));
async function emptyTrash(all) {
  const t = state.trash || {};
  const ok = await confirmBox(all ? {
    title: "Empty the entire Trash?",
    body: `This permanently deletes everything in the Trash (${t.count ?? "all"} item(s)), including files you trashed yourself, not just Mac Clean's. This can't be undone.`,
    ok: "Empty entire Trash", danger: true,
  } : {
    title: "Delete Mac Clean's items permanently?",
    body: `This permanently deletes only the items Mac Clean moved to the Trash (about ${fmtBytes(t.moved_by_us || 0)}). Anything else in your Trash stays. This can't be undone: put back anything you still need first.`,
    ok: "Delete Mac Clean's items", danger: true,
  });
  if (!ok) return;
  toast("Deleting… (macOS may ask to let Mac Clean control Finder: click OK)", 120000);
  try {
    const r = await post("/api/trash/empty", { confirm: true, all: !!all });
    let msg = r.ok ? `Done. Freed ${fmtBytes(r.freed)}.` : `Could not finish: ${r.error}`;
    if (r.skipped_old) msg += ` ${r.skipped_old} older item(s) left in the Trash (empty them in Finder).`;
    toast(msg, 9000);
  } catch (e) { toast(`Could not empty: ${e.message}`); }
  await refreshStats();
  loadTrash();
}
$("#trash-empty").addEventListener("click", () => emptyTrash(false));
$("#trash-empty-all").addEventListener("click", () => emptyTrash(true));

/* ---------- free memory ---------- */
function renderMemStrip(s) {
  const m = s.memory;
  $("#mem-strip").innerHTML = "";
  $("#mem-strip").append(
    el("span", {}, el("b", {}, "Used"), `${fmtBytes(m.used)} of ${fmtBytes(m.total)}`),
    el("span", {}, el("b", {}, "Swap"), `${fmtBytes(m.swap_used)} of ${fmtBytes(m.swap_total)}`),
    el("span", {}, el("b", {}, "Compressed"), fmtBytes(m.compressed)),
    el("span", {}, el("b", {}, "Uptime"), fmtUptime(s.uptime)));
  const adv = $("#mem-advice");
  adv.innerHTML = "";
  if (m.swap_total && m.swap_used / m.swap_total > 0.7) adv.append(el("div", { class: "rec bad" }, el("div", {},
    el("div", { class: "rec-title" }, "Memory pressure is high"),
    el("div", { class: "rec-body" }, `Swap is ${fmtBytes(m.swap_used)}. Quit apps you aren't using below${s.uptime > 3 * 86400 ? ", or restart (up " + fmtUptime(s.uptime) + ")" : ""}.`))));
}
async function loadMemory() {
  if (state.stats) renderMemStrip(state.stats);
  const list = $("#mem-list");
  list.innerHTML = "";
  list.append(spinner("Reading running apps…"));
  const apps = await api("/api/apps/memory");
  list.innerHTML = "";
  const top = apps[0]?.mem || 1;
  for (const a of apps) {
    const quit = el("button", { class: "btn small" }, "Quit");
    if (a.security) { quit.disabled = true; quit.title = "Company security / IT tool"; quit.textContent = "Locked"; }
    else if (a.terminal) { quit.disabled = true; quit.title = "Quitting it closes all your terminals"; quit.textContent = "Terminal · locked"; }
    else armed(quit, "Confirm quit", async () => {
      const r = await post("/api/apps/quit", { id: a.id });
      toast(r.ok ? `${a.name} quit. Freed about ${fmtBytes(a.mem)} of memory.` : `${a.name} didn't quit: ${r.error || "it may be asking to save"}`, 6000);
      setTimeout(loadMemory, 800);
      refreshStats();
    });
    list.append(el("div", { class: "row-item mem-row" },
      el("div", { class: "app-ico" }, a.name.slice(0, 1)),
      el("div", {}, el("div", { class: "row-name" }, a.name, a.security ? el("span", { class: "tag" }, "IT / security") : null),
        el("div", { class: "row-note" }, `${a.procs} process${a.procs === 1 ? "" : "es"}`),
        el("div", { class: "meter" }, el("span", { style: `width:${Math.max(2, (100 * a.mem) / top)}%` }))),
      quit,
      el("div", { class: "row-size" }, fmtBytes(a.mem))));
  }
  list.append(el("p", { class: "muted small" }, "Quitting your terminal app ends whatever runs in it."));
}
$("#mem-refresh").addEventListener("click", loadMemory);

/* ---------- startup items ---------- */
const impactText = (a) => a.running ? `Running now · ${fmtBytes(a.mem)} memory · ${(a.cpu || 0).toFixed(1)}% CPU` : "Not running now";
const impactTag = (a) => a.heavy ? el("span", { class: "tag warn" }, "heavy") : null;
async function loadStartup() {
  for (const id of ["#st-login", "#st-user", "#st-system"]) { $(id).innerHTML = ""; }
  $("#st-login").append(spinner("Reading… (macOS may ask to let Mac Clean control System Events: click OK)"));
  let d;
  try { d = await api("/api/startup"); } catch (e) { $("#st-login").innerHTML = ""; $("#st-login").append(el("div", { class: "empty" }, e.message)); return; }
  const login = $("#st-login");
  login.innerHTML = "";
  if (d.login == null) login.append(el("div", { class: "empty" }, "Couldn't read login items. Allow Mac Clean under System Settings → Privacy & Security → Automation → System Events."));
  else if (!d.login.length) login.append(el("div", { class: "empty" }, "No login items."));
  const heavyFirst = (a, b) => (b.mem || 0) - (a.mem || 0) || (b.cpu || 0) - (a.cpu || 0);
  (d.login || []).sort(heavyFirst); d.user.sort(heavyFirst); d.system.sort(heavyFirst);
  for (const li of d.login || []) {
    const b = el("button", { class: "btn small" }, "Remove");
    if (li.security) { b.disabled = true; b.textContent = "Locked"; }
    else armed(b, "Confirm remove", async () => {
      const r = await post("/api/startup/remove-login", { id: li.id });
      toast(r.ok ? `${li.name} won't open at login any more.` : `Couldn't remove: ${r.error}`);
      loadStartup();
    });
    login.append(el("div", { class: "row-item st-row" }, el("div", { class: "app-ico" }, li.name.slice(0, 1)),
      el("div", {}, el("div", { class: "row-name" }, li.name, li.security ? el("span", { class: "tag" }, "IT / security") : null, impactTag(li)),
        el("div", { class: "row-note" }, impactText(li)), el("div", { class: "row-path" }, li.path)), b));
  }
  const agentRow = (a, editable) => {
    let ctl;
    if (!editable || a.security) {
      ctl = el("span", { class: "status " + (a.enabled ? "on" : "off") }, a.security ? "IT / security · locked" : a.enabled ? "On" : "Off");
    } else {
      ctl = el("button", { class: "btn small" + (a.enabled ? "" : " primary") }, a.enabled ? "Turn off" : "Turn on");
      ctl.addEventListener("click", async () => {
        const r = await post("/api/startup/toggle", { id: a.id, enable: !a.enabled });
        toast(r.ok ? `${a.label} turned ${a.enabled ? "off" : "on"}.` : `Couldn't change it: ${r.error}`);
        loadStartup();
      });
    }
    return el("div", { class: "row-item st-row" }, el("div", { class: "app-ico" }, a.kind === "Daemon" ? "D" : "A"),
      el("div", {}, el("div", { class: "row-name" }, a.label, impactTag(a)), el("div", { class: "row-note" }, impactText(a)),
        el("div", { class: "row-path" }, a.program || a.plist)), ctl);
  };
  const user = $("#st-user");
  user.innerHTML = "";
  if (!d.user.length) user.append(el("div", { class: "empty" }, "None."));
  d.user.forEach((a) => user.append(agentRow(a, true)));
  const sys = $("#st-system");
  sys.innerHTML = "";
  d.system.forEach((a) => sys.append(agentRow(a, false)));
}
$("#startup-refresh").addEventListener("click", loadStartup);

/* ---------- speed up ---------- */
async function restartMac() {
  const ok = await confirmBox({
    title: "Restart the Mac now?",
    body: "Every app is asked to quit, including terminals and anything running in them (for example Claude Code sessions). Apps with unsaved work ask you first and can cancel the restart. Save your work before you continue.",
    ok: "Restart", danger: true,
  });
  if (!ok) return;
  const r = await post("/api/restart", { confirm: true });
  toast(r.ok ? "Restarting… (an app with unsaved work may ask first)" : `Couldn't restart: ${r.error || "allow Mac Clean to control System Events"}`, 8000);
}
function familyRow(g, extra) {
  const top = extra.top || 1;
  return el("div", { class: "row-item mem-row" },
    el("div", { class: "app-ico" }, g.name.slice(0, 1)),
    el("div", {}, el("div", { class: "row-name" }, g.name, g.security ? el("span", { class: "tag" }, "IT / security · locked") : null,
        g.front ? el("span", { class: "tag ok" }, "in front") : null, g.background_busy && !g.security ? el("span", { class: "tag warn" }, "busy in background") : null),
      el("div", { class: "row-note" }, `${g.procs} process${g.procs === 1 ? "" : "es"} · ${g.cpu.toFixed(0)}% CPU · ${fmtBytes(g.mem)} memory`),
      el("div", { class: "meter" }, el("span", { style: `width:${Math.max(2, (100 * g.cpu) / top)}%` }))),
    extra.btn || el("span"),
    el("div", { class: "row-size" }, `${g.cpu.toFixed(0)}%`));
}
function quitBtn(g, after) {
  if (g.itself || g.front) return null;
  const b = el("button", { class: "btn small" }, g.mem >= 1024 ** 3 ? `Quit · frees ~${fmtBytes(g.mem)}` : "Quit");
  if (g.security) { b.disabled = true; b.textContent = "Locked"; b.title = "Company security / IT tool"; }
  else if (g.terminal) { b.disabled = true; b.textContent = "Terminal · locked"; b.title = "Quitting it closes all your terminals"; }
  else armed(b, "Confirm quit", async () => {
    const r = await post("/api/apps/quit", { id: g.id });
    toast(r.ok ? `${g.name} quit. Freed about ${fmtBytes(g.mem)}.${/chrome|edge|brave|arc/i.test(g.name) ? " Reopen it later: your tabs come back." : ""}`
      : `${g.name} didn't quit: ${r.error || "it may be asking to save"}`, 7000);
    setTimeout(after, 800);
    refreshStats();
  });
  return b;
}
const openPane = (pane) => post("/api/settings/open", { pane });
const recRow = (lvl, title, body, btn) => el("div", { class: `rec ${lvl}` }, el("div", {}, el("div", { class: "rec-title" }, title), el("div", { class: "rec-body" }, body)), btn || null);
async function loadTips() {
  const box = $("#speed-tips");
  box.innerHTML = "";
  let t;
  try { t = await api("/api/tips"); } catch (e) { return; }
  for (const b of t.browsers) {
    const lvl = b.on === false ? "warn" : "good";
    const body = b.on === false ? `Off. Turn it on: type ${b.where} in ${b.browser}'s address bar. Tabs you haven't used for a while then sleep and free memory.`
      : b.on ? `On${b.note ? " (" + b.note + ")" : ""}: tabs you don't use sleep and free memory.` : `${b.note}. Check it at ${b.where}.`;
    box.append(recRow(lvl, `${b.browser}: ${b.feature} ${b.on === false ? "is off" : b.on ? "is on" : ""}`, body));
  }
  const v = t.visual;
  const vis = v.reduce_transparency && v.reduce_motion;
  box.append(recRow(vis ? "good" : "warn", vis ? "Light visual effects: on" : "Reduce transparency and motion",
    vis ? "Transparency and motion are already reduced." : `${v.reduce_transparency ? "" : "Transparency is on. "}${v.reduce_motion ? "" : "Motion effects are on. "}Turning them off makes windows and Mission Control feel smoother on a busy Mac. System Settings → Accessibility → Display.`,
    vis ? null : el("button", { class: "btn small", onclick: () => openPane("display") }, "Open Display settings")));
  const th = t.thermal;
  box.append(recRow(th.throttled ? "bad" : "good", th.throttled ? `Running hot: slowed to ${th.speed_limit}%` : "Temperature OK",
    th.throttled ? "macOS is slowing the CPU to cool down. Keep vents clear, use a hard surface, quit heavy apps." : "macOS is not slowing the CPU for heat."));
  if (th.low_power) box.append(recRow("warn", "Low Power Mode is on", "It saves battery but makes the Mac slower. Turn it off when plugged in: System Settings → Battery.",
    el("button", { class: "btn small", onclick: () => openPane("battery") }, "Open Battery settings")));
}
async function loadHelpers(force) {
  const list = $("#speed-helpers");
  list.innerHTML = "";
  list.append(spinner("Reading background helpers…"));
  let j = await api(`/api/helpers${force ? "?start=1" : ""}`);
  while (j.status === "scanning") { await sleep(600); j = await api("/api/helpers"); }
  list.innerHTML = "";
  if (j.status === "error") { list.append(el("div", { class: "empty" }, j.error)); return; }
  const d = j.result;
  list.append(el("div", { class: "row-item" }, el("div", { class: "app-ico" }, "◌"),
    el("div", {}, el("div", { class: "row-name" }, `${d.helpers.length} helpers installed · ${d.running} running now · ${d.updaters} are updaters`),
      el("div", { class: "row-note" }, "Updaters only need to run now and then; apps still update when you open them.")),
    el("button", { class: "btn small", onclick: () => openPane("login") }, "Allow in the Background…"), el("span")));
  for (const a of d.helpers.slice(0, 20)) {
    let ctl;
    if (a.security) ctl = el("span", { class: "status on" }, "IT / security · locked");
    else if (!a.editable) ctl = el("span", { class: "status " + (a.enabled ? "on" : "off") }, a.enabled ? "System-wide" : "Off");
    else {
      ctl = el("button", { class: "btn small" + (a.enabled ? "" : " primary") }, a.enabled ? "Turn off" : "Turn on");
      ctl.addEventListener("click", async () => {
        const r = await post("/api/startup/toggle", { id: a.id, enable: !a.enabled });
        toast(r.ok ? `${a.label} turned ${a.enabled ? "off" : "on"}.` : `Couldn't change it: ${r.error}`);
        loadHelpers(true);
      });
    }
    list.append(el("div", { class: "row-item st-row" }, el("div", { class: "app-ico" }, a.vendor.slice(0, 1)),
      el("div", {}, el("div", { class: "row-name" }, a.label, el("span", { class: "tag" }, a.vendor), a.updater ? el("span", { class: "tag" }, "updater") : null, impactTag(a)),
        el("div", { class: "row-note" }, impactText(a)), el("div", { class: "row-path" }, a.program || a.plist)), ctl));
  }
  if (d.helpers.length > 20) list.append(el("p", { class: "muted small" }, `…and ${d.helpers.length - 20} more on the Startup Items page.`));
}
async function loadSpeed() {
  const s = state.stats || await api("/api/stats");
  const rs = $("#speed-restart");
  rs.innerHTML = "";
  const r = s.restart || {};
  const btn = el("button", { class: "btn small" + (r.advise ? " primary" : ""), onclick: restartMac }, "Restart…");
  rs.append(el("div", { class: `rec ${r.advise ? "bad" : "good"}` },
    el("div", {}, el("div", { class: "rec-title" }, r.advise ? "Restart to speed up" : "No restart needed"),
      el("div", { class: "rec-body" }, r.advise ? `Your Mac is ${r.reason}. A restart clears memory and swap, and is the single biggest speed-up right now.`
        : `On for ${fmtUptime(s.uptime)}, swap ${r.swap_pct ?? 0}% full.`)), btn));
  const bg = $("#speed-bg"), tools = $("#speed-tools"), tabs = $("#speed-tabs");
  for (const x of [bg, tools]) { x.innerHTML = ""; x.append(spinner("Reading…")); }
  const h = await api("/api/hogs");
  bg.innerHTML = "";
  const busy = h.apps.filter((g) => g.cpu >= 1 || g.mem > 500 * 1024 ** 2).slice(0, 10);
  const top = Math.max(1, ...busy.map((g) => g.cpu));
  if (!busy.length) bg.append(el("div", { class: "empty" }, "Nothing busy. "));
  for (const g of busy) {
    bg.append(familyRow(g, { top, btn: quitBtn(g, loadSpeed) }));
  }
  tabs.innerHTML = "";
  if (!h.tabs.length) tabs.append(el("span", {}, "No Chromium browsers open (Safari and Firefox aren't counted)."));
  for (const t of h.tabs) tabs.append(el("span", {}, el("b", {}, t.browser), `${t.count} tab/extension processes`));
  tools.innerHTML = "";
  if (!h.tools.length) tools.append(el("div", { class: "empty" }, "None using much."));
  const ttop = Math.max(1, ...h.tools.map((g) => g.cpu));
  for (const g of h.tools) tools.append(familyRow(g, { top: ttop }));
  $("#pill-speed").textContent = r.advise ? "!" : "";
  loadTips();
  loadHelpers(false);
  loadSpotlight(false);
}
async function loadSpotlight(force) {
  const list = $("#spot-list");
  list.innerHTML = "";
  list.append(spinner("Looking for generated-file folders in your projects…"));
  let j = await api(`/api/spotlight${force ? "?start=1" : ""}`);
  while (j.status === "scanning") { await sleep(800); j = await api("/api/spotlight"); }
  list.innerHTML = "";
  if (j.status === "error") { list.append(el("div", { class: "empty" }, j.error)); return; }
  const d = j.result;
  list.append(el("div", { class: "row-item" }, el("div", { class: "app-ico" }, "⌕"),
    el("div", {}, el("div", { class: "row-name" }, `Spotlight: ${d.status.replace(/\.$/, "")}`),
      el("div", { class: "row-note" }, `Indexing uses ${d.cpu}% CPU right now · ${d.folders.length} folder(s) with about ${d.total_files.toLocaleString()} generated files found`)), el("span"), el("span")));
  for (const f of d.folders.slice(0, 25)) {
    list.append(el("div", { class: "row-item" }, el("div", { class: "app-ico" }, "▤"),
      el("div", {}, el("div", { class: "row-name" }, f.path.split("/").slice(-2).join("/")), el("div", { class: "row-path" }, f.path)),
      el("button", { class: "btn small", onclick: () => post("/api/spotlight/open", { id: f.id }) }, "Exclude…"),
      el("div", { class: "row-size" }, f.files >= 50000 ? "50k+ files" : `${f.files.toLocaleString()} files`)));
  }
}
$("#speed-refresh").addEventListener("click", () => { refreshStats().then(loadSpeed); });

/* ---------- network ---------- */
const mbps = (bytesPerSec) => `${((bytesPerSec * 8) / 1e6).toFixed(bytesPerSec * 8 >= 1e7 ? 0 : 2)} Mbps`;
function sigLabel(dbm) {
  if (dbm == null) return "–";
  return dbm >= -55 ? "Excellent" : dbm >= -67 ? "Good" : dbm >= -75 ? "Fair" : "Weak";
}
async function loadNetwork() {
  const cards = $("#net-cards");
  cards.innerHTML = "";
  cards.append(spinner("Reading your connection…"));
  const n = await api("/api/network");
  const w = n.wifi || {};
  cards.innerHTML = "";
  const card = (label, big, sub) => el("div", { class: "card stat" }, el("div", { class: "muted" }, label), el("div", { class: "big" }, big), el("div", { class: "muted small" }, sub || ""));
  cards.append(card("Connected through", n.active || n.interface || "–", n.interface || ""));
  if (w.connected) {
    cards.append(card("Wi-Fi band", w.band, `channel ${w.channel} · ${w.width || "?"} MHz · ${w.standard || ""}`));
    cards.append(card("Link speed", `${w.rate ?? "–"} Mbps`, `this Mac supports ${w.supports || "?"}`));
    cards.append(card("Signal", sigLabel(w.signal), `${w.signal ?? "–"} dBm (noise ${w.noise ?? "–"} dBm)`));
  }
  const adv = $("#net-advice");
  adv.innerHTML = "";
  for (const a of n.advice) adv.append(el("div", { class: `rec ${a.lvl}` }, el("div", {}, el("div", { class: "rec-title" }, a.t), el("div", { class: "rec-body" }, a.b))));
  $("#net-note").textContent = n.note;
  const sv = $("#net-services");
  sv.innerHTML = "";
  n.services.forEach((x, i) => sv.append(el("div", { class: "row-item" }, el("div", { class: "app-ico" }, String(i + 1)),
    el("div", {}, el("div", { class: "row-name" }, x.name, x.device === n.interface ? el("span", { class: "tag ok" }, "in use") : null), el("div", { class: "row-path" }, x.device || "")), el("span"), el("span"))));
  loadWifiLog();
  loadSaved();
  loadUsage();
  clearInterval(state.netTimer);
  state.netTimer = setInterval(() => { if (state.view === "network" && !document.hidden) loadUsage(); }, 4000);
}
async function loadUsage() {
  if (state.usageBusy) return;
  state.usageBusy = true;
  try {
    const rows = await api("/api/network/usage");
    const box = $("#net-usage");
    box.innerHTML = "";
    if (!rows.length) box.append(el("div", { class: "empty" }, "Nothing is using the network this second."));
    const top = Math.max(1, ...rows.map((r) => r.down + r.up));
    for (const r of rows.slice(0, 10)) box.append(el("div", { class: "row-item mem-row" }, el("div", { class: "app-ico" }, r.name.slice(0, 1)),
      el("div", {}, el("div", { class: "row-name" }, r.name), el("div", { class: "row-note" }, `↓ ${mbps(r.down)} · ↑ ${mbps(r.up)}`),
        el("div", { class: "meter" }, el("span", { style: `width:${Math.max(2, (100 * (r.down + r.up)) / top)}%` }))),
      el("span"), el("div", { class: "row-size" }, `${fmtBytes(r.down + r.up)}/s`)));
  } catch (e) { /* ignore */ }
  state.usageBusy = false;
}
$("#net-refresh").addEventListener("click", loadNetwork);
async function loadWifiLog() {
  const box = $("#net-wifilog");
  const d = await api("/api/wifi/log");
  const pts = d.points;
  if (pts.length < 2) { box.innerHTML = '<div class="muted">Recording… the chart appears after two readings (10 minutes on Wi-Fi).</div>'; return; }
  const W = 760, H = 170, P = 44, lo = -95, hi = -30;
  const t0 = pts[0].t, t1 = pts[pts.length - 1].t;
  const x = (t) => P + ((t - t0) / Math.max(1, t1 - t0)) * (W - P - 10);
  const y = (v) => H - 22 - ((Math.max(lo, Math.min(hi, v)) - lo) / (hi - lo)) * (H - 40);
  let path = "";
  pts.forEach((p, i) => { path += `${i && p.t - pts[i - 1].t < 1200 ? "L" : "M"}${x(p.t).toFixed(1)},${y(p.s).toFixed(1)} `; });  // gap = Mac asleep / off Wi-Fi
  const when = (t) => new Date(t * 1000).toLocaleString(undefined, { weekday: "short", hour: "2-digit", minute: "2-digit" });
  box.innerHTML = `<svg viewBox="0 0 ${W} ${H}" class="chart-svg" role="img" aria-label="Wi-Fi signal over time">
    <line x1="${P}" y1="${y(-70)}" x2="${W - 10}" y2="${y(-70)}" class="grid"/>
    <text x="${P - 6}" y="${y(-70) + 4}" text-anchor="end" class="axis">−70</text>
    <text x="${P - 6}" y="${y(hi) + 4}" text-anchor="end" class="axis">${hi}</text><text x="${P - 6}" y="${y(lo) + 4}" text-anchor="end" class="axis">${lo} dBm</text>
    <path d="${path}" class="line"/>
    <text x="${P}" y="${H - 4}" class="axis">${when(t0)}</text><text x="${W - 10}" y="${H - 4}" text-anchor="end" class="axis">${when(t1)}</text></svg>`;
  box.append(el("div", { class: "strip" }, el("span", {}, el("b", {}, "Average"), `${d.avg} dBm (${sigLabel(d.avg)})`),
    el("span", {}, el("b", {}, "Worst"), `${d.min} dBm`), el("span", {}, el("b", {}, "Time weak"), `${d.weak_pct}%`)));
}
async function loadSaved() {
  const box = $("#net-saved");
  box.innerHTML = "";
  const d = await api("/api/wifi/saved");
  if (!d.networks.length) { box.append(el("div", { class: "empty" }, "No saved networks.")); return; }
  const det = el("details", { class: "hist" }, el("summary", {}, el("span", {}, `${d.networks.length} saved networks`),
    el("span", { class: "muted small" }, d.networks.length > 30 ? "Many saved: forget the ones you won't use again" : "")));
  d.networks.forEach((n, i) => {
    const b = el("button", { class: "btn small" }, "Forget…");
    b.addEventListener("click", async () => {
      const ok = await confirmBox({ title: `Forget “${n}”?`, body: "Your Mac will no longer join it automatically and its saved password is removed. macOS asks for your admin password. You can join it again later by typing the password.", ok: "Forget", danger: true });
      if (!ok) return;
      b.disabled = true;
      const r = await post("/api/wifi/forget", { name: n, confirm: true });
      toast(r.ok ? `Forgot ${n}.` : `Not changed: ${r.error}`, 6000);
      loadSaved();
    });
    det.append(el("div", { class: "row-item" }, el("div", { class: "app-ico" }, String(i + 1)), el("div", {}, el("div", { class: "row-name" }, n)), b, el("span")));
  });
  box.append(det);
}
$("#net-dns").addEventListener("click", async () => {
  const b = $("#net-dns"), out = $("#net-dns-out");
  b.disabled = true; out.innerHTML = ""; out.append(spinner("Asking each DNS server for 6 sites…"));
  let j = await post("/api/dns");
  while (j.status === "scanning") { await sleep(700); j = await api("/api/dns"); }
  out.innerHTML = ""; b.disabled = false;
  if (j.status !== "done") { out.append(el("div", { class: "empty" }, `DNS check failed: ${j.error || "no connection?"}`)); return; }
  const d = j.result;
  const ok = d.servers.filter((r) => r.ms != null);
  const best = ok.length ? Math.min(...ok.map((r) => r.ms)) : null;
  const top = Math.max(1, ...ok.map((r) => r.ms));
  for (const r of d.servers) out.append(el("div", { class: "row-item mem-row" }, el("div", { class: "app-ico" }, r.label.slice(0, 1)),
    el("div", {}, el("div", { class: "row-name" }, r.label, r.ms != null && r.ms === best ? el("span", { class: "tag ok" }, "fastest") : null),
      el("div", { class: "row-note" }, `${r.ip} · answered ${r.answered} of ${r.asked}`),
      el("div", { class: "meter" }, el("span", { style: `width:${r.ms == null ? 0 : Math.max(2, (100 * r.ms) / top)}%` }))),
    el("span"), el("div", { class: "row-size" }, r.ms == null ? "no answer" : `${r.ms} ms`)));
  out.append(recRow(d.company ? "warn" : "good", "What to do", d.advice));
});
$("#net-speed").addEventListener("click", async () => {
  const b = $("#net-speed"), out = $("#net-speed-out");
  b.disabled = true; b.textContent = "Testing… (about 20 s)";
  out.innerHTML = "";
  out.append(spinner("Measuring download, upload and responsiveness…"));
  let j = await post("/api/speedtest");
  while (j.status === "scanning") { await sleep(1000); j = await api("/api/speedtest"); }
  out.innerHTML = "";
  if (j.status === "done") {
    const r = j.result;
    out.append(el("span", {}, el("b", {}, "↓"), `${r.down_mbps} Mbps`), el("span", {}, el("b", {}, "↑"), `${r.up_mbps} Mbps`),
      el("span", {}, el("b", {}, "Responsiveness"), r.rpm ? `${r.rpm} RPM` : "–"), el("span", {}, el("b", {}, "Idle latency"), r.latency_ms ? `${Math.round(r.latency_ms)} ms` : "–"));
  } else out.append(el("span", {}, `Speed test failed: ${j.error || "no connection?"}`));
  b.disabled = false; b.textContent = "Run speed test";
});

/* ---------- uninstaller ---------- */
async function loadApps(force) {
  const list = $("#app-list");
  if (!state.apps || force) { list.innerHTML = ""; list.append(spinner("Measuring your apps (up to a minute)…")); }
  let r = await api(`/api/apps/installed${force ? "?start=1" : ""}`);
  while (r.status === "scanning") { await sleep(900); r = await api("/api/apps/installed"); }
  if (r.status === "error") { list.innerHTML = ""; list.append(el("div", { class: "empty" }, r.error)); return; }
  state.apps = r.result;
  renderApps();
}
function renderApps() {
  const q = $("#app-search").value.trim().toLowerCase();
  const list = $("#app-list");
  list.innerHTML = "";
  const apps = (state.apps || []).filter((a) => !q || a.name.toLowerCase().includes(q) || a.bundle_id.toLowerCase().includes(q));
  const idle = (a) => (a.unused_days == null ? 1e6 : a.unused_days);  // never opened counts as least used
  if ($("#app-sort").value === "unused") apps.sort((x, y) => idle(y) - idle(x) || y.size - x.size);
  else apps.sort((x, y) => y.size - x.size);
  for (const a of apps) {
    const btn = el("button", { class: "btn small" }, "Uninstall…");
    if (a.locked) { btn.disabled = true; btn.textContent = "Locked"; btn.title = "Company security / IT tool"; }
    btn.addEventListener("click", () => openUninstall(a, row));
    const row = el("div", { class: "app-block" }, el("div", { class: "row-item st-row" },
      el("div", { class: "app-ico" }, a.name.slice(0, 1)),
      el("div", {}, el("div", { class: "row-name" }, a.name, a.running ? el("span", { class: "tag ok" }, "running") : null, a.locked ? el("span", { class: "tag" }, "IT / security") : null,
          !a.running && idle(a) >= 180 ? el("span", { class: "tag warn" }, a.unused_days == null ? "never opened" : "unused 6+ months") : null),
        el("div", { class: "row-note" }, `${a.unused_days != null ? "Last opened " + ago(a.unused_days) + " (" + a.last_used + ")" : "Never opened (or unknown)"} · ${a.bundle_id || "no bundle id"}`)),
      btn, el("div", { class: "row-size" }, fmtBytes(a.size))));
    list.append(row);
  }
  if (!apps.length) list.append(el("div", { class: "empty" }, "No apps match."));
}
async function openUninstall(a, row) {
  row.querySelector(".uninstall-panel")?.remove();
  const panel = el("div", { class: "uninstall-panel" }, spinner("Finding leftover files…"));
  row.append(panel);
  let d;
  try { d = await api(`/api/apps/leftovers?id=${a.id}`); } catch (e) { panel.innerHTML = ""; panel.append(el("div", { class: "empty" }, e.message)); return; }
  for (const it of d.items) state.selected[it.id] = true;
  const draw = () => {
    panel.innerHTML = "";
    if (a.running) panel.append(el("div", { class: "rec bad" }, el("div", {}, el("div", { class: "rec-title" }, `${a.name} is running`), el("div", { class: "rec-body" }, "Quit it first, then uninstall."))));
    d.items.forEach((it) => panel.append(itemRow(it, draw)));
    const sel = d.items.filter((i) => state.selected[i.id]);
    panel.append(el("div", { class: "row-actions" },
      el("span", { class: "muted" }, `${sel.length} selected · ${fmtBytes(sel.reduce((s, i) => s + i.size, 0))}`),
      el("button", { class: "btn", onclick: () => panel.remove() }, "Cancel"),
      el("button", { class: "btn primary", onclick: () => cleanItems(sel, () => { panel.remove(); loadApps(true); }) }, "Move to Trash")));
  };
  draw();
}
$("#app-search").addEventListener("input", renderApps);
$("#app-sort").addEventListener("change", renderApps);
$("#apps-refresh").addEventListener("click", () => loadApps(true));

/* ---------- disk map ---------- */
const LENS_COLORS = ["#7c5cff", "#4f8cff", "#2fb7a3", "#e0a63a", "#e0607e", "#9a6bd8", "#3fa7d6", "#7cb342", "#d9774b", "#5c6bc0"];
function squarify(nodes, rect) {
  const out = [];
  let row = [];
  const sum = (r) => r.reduce((a, n) => a + n.area, 0);
  const worst = (r, len) => {
    const s = sum(r), mx = Math.max(...r.map((n) => n.area)), mn = Math.min(...r.map((n) => n.area));
    return Math.max((len * len * mx) / (s * s), (s * s) / (len * len * mn));
  };
  const layout = (r, rc) => {
    const s = sum(r);
    if (rc.w >= rc.h) {
      const cw = s / rc.h; let cy = rc.y;
      for (const n of r) { const nh = n.area / cw; out.push({ ...n, x: rc.x, y: cy, w: cw, h: nh }); cy += nh; }
      return { x: rc.x + cw, y: rc.y, w: rc.w - cw, h: rc.h };
    }
    const rh = s / rc.w; let cx = rc.x;
    for (const n of r) { const nw = n.area / rh; out.push({ ...n, x: cx, y: rc.y, w: nw, h: rh }); cx += nw; }
    return { x: rc.x, y: rc.y + rh, w: rc.w, h: rc.h - rh };
  };
  for (const n of nodes) {
    const len = Math.min(rect.w, rect.h);
    if (!row.length || worst([...row, n], len) <= worst(row, len)) row.push(n);
    else { rect = layout(row, rect); row = [n]; }
  }
  if (row.length) layout(row, rect);
  return out;
}
async function loadLens(path, force) {
  state.lensPath = path || null;
  const map = $("#lens-map"), list = $("#lens-list");
  map.innerHTML = ""; list.innerHTML = "";
  map.append(spinner("Measuring folders… big folders like Library can take a minute."));
  const qs = `path=${encodeURIComponent(path || "")}${force ? "&start=1" : ""}`;
  let r;
  try {
    r = await api(`/api/lens?${qs}`);
    while (r.status === "scanning") { await sleep(1000); if (state.view !== "lens" || state.lensPath !== (path || null)) return; r = await api(`/api/lens?path=${encodeURIComponent(path || "")}`); }
  } catch (e) { map.innerHTML = ""; map.append(el("div", { class: "empty" }, e.message)); return; }
  if (r.status === "error") { map.innerHTML = ""; map.append(el("div", { class: "empty" }, r.error)); return; }
  const d = r.result;
  state.lensPath = d.path;
  // breadcrumbs
  const crumbs = $("#lens-crumbs");
  crumbs.innerHTML = "";
  const home = d.path.split("/").slice(0, 3).join("/");
  let acc = home;
  crumbs.append(el("button", { class: "link", onclick: () => loadLens(home) }, "Home"));
  for (const part of d.path.slice(home.length).split("/").filter(Boolean)) {
    acc += "/" + part;
    const target = acc;
    crumbs.append(" / ", el("button", { class: "link", onclick: () => loadLens(target) }, part));
  }
  crumbs.append(el("span", { class: "muted" }, `  ·  ${fmtBytes(d.total)}`));
  // treemap
  map.innerHTML = "";
  const items = d.items.filter((i) => i.size > 0);
  const realTotal = items.reduce((a, i) => a + i.size, 0) || 1;
  // Show the biggest items; group the long tail into one box (all of them are in the list below).
  const MAX = 10;
  const shown = items.slice(0, MAX);
  const restItems = items.slice(shown.length);
  const rest = restItems.reduce((a, i) => a + i.size, 0);
  const nodes = shown.map((i, n) => ({ i, n, size: i.size }));
  if (rest > 0) nodes.push({ i: { name: `${restItems.length} smaller item${restItems.length === 1 ? "" : "s"}`, size: rest, other: true }, n: 99, size: rest });
  // One huge folder would squash the rest into slivers: give every box at least a readable minimum area.
  // Labels always show the real size and share.
  const FLOOR = Math.min(0.04, 0.4 / Math.max(1, nodes.length - 1));  // small boxes take at most ~40% together
  const share = nodes.map((n) => n.size / realTotal);
  const raised = share.map((x) => Math.max(x, FLOOR));
  const norm = raised.reduce((a, x) => a + x, 0);
  const enlarged = raised.some((x, k) => x > share[k] * 1.5);
  const W = 1000, H = 440;
  nodes.forEach((n, k) => { n.area = (raised[k] / norm) * W * H; n.pct = share[k] * 100; });
  nodes.sort((x, y) => y.area - x.area);
  for (const b of squarify(nodes, { x: 0, y: 0, w: W, h: H })) {
    const it = b.i;
    const pct = b.pct >= 1 ? `${b.pct.toFixed(0)}%` : "<1%";
    const box = el("div", {
      class: "tm" + (it.dir ? " dir" : "") + (it.other ? " other" : ""),
      style: `left:${(b.x / W) * 100}%;top:${(b.y / H) * 100}%;width:${(b.w / W) * 100}%;height:${(b.h / H) * 100}%;background:${it.other ? "rgba(255,255,255,.08)" : LENS_COLORS[b.n % LENS_COLORS.length]}`,
      title: `${it.name} · ${fmtBytes(it.size)} · ${pct}${it.dir ? " · click to open" : it.other ? " · see the list below" : ""}`,
    });
    if (b.w > 60 && b.h > 30) box.append(el("div", { class: "tm-name" }, it.name), el("div", { class: "tm-size" }, `${fmtBytes(it.size)} · ${pct}`));
    else if (b.w > 34 && b.h > 16) box.append(el("div", { class: "tm-size" }, fmtBytes(it.size)));
    if (it.dir) box.addEventListener("click", () => loadLens(it.path));
    if (it.other) box.addEventListener("click", () => $("#lens-list").scrollIntoView({ behavior: "smooth" }));
    map.append(box);
  }
  $("#lens-note").textContent = (enlarged ? "Small items are drawn bigger so you can read them; sizes and % are real. " : "")
    + `All ${items.length} item${items.length === 1 ? "" : "s"} are listed below.`;
  // list with actions
  for (const it of items.slice(0, 60)) {
    const open = it.dir ? el("button", { class: "btn small", onclick: () => loadLens(it.path) }, "Open") : el("span");
    const trash = it.protected ? el("span", { class: "tag" }, "protected")
      : el("button", { class: "btn small", onclick: () => cleanItems([it], () => loadLens(d.path, true)) }, "Trash…");
    list.append(el("div", { class: "row-item lens-row" },
      el("div", { class: "app-ico" }, it.dir ? "▸" : "·"),
      el("div", {}, el("div", { class: "row-name" }, it.name), el("div", { class: "row-path" }, it.path),
        el("div", { class: "meter" }, el("span", { style: `width:${Math.max(1, (100 * it.size) / realTotal)}%` }))),
      el("div", { class: "row-actions" }, open, it.id ? el("button", { class: "btn small", onclick: () => post("/api/reveal", { id: it.id }) }, "Show") : null, trash),
      el("div", { class: "row-size" }, fmtBytes(it.size))));
  }
}
$("#lens-rescan").addEventListener("click", () => loadLens(state.lensPath, true));

async function loadHiddenSpace(force) {
  const box = $("#lens-hidden");
  box.innerHTML = "";
  box.append(spinner("Checking purgeable space, snapshots and Office data…"));
  let j = await api(`/api/hidden-space${force ? "?start=1" : ""}`);
  while (j.status === "scanning") { await sleep(800); j = await api("/api/hidden-space"); }
  box.innerHTML = "";
  if (j.status === "error") { box.append(el("div", { class: "empty" }, j.error)); return; }
  const h = j.result;
  box.append(recRow(h.purgeable > 1024 ** 3 ? "warn" : "good", `Purgeable space: ${fmtBytes(h.purgeable)}`,
    `Finder shows ${fmtBytes(h.finder_free)} free, apps see ${fmtBytes(h.free)}. The difference is purgeable: iCloud copies, caches and snapshots macOS removes by itself when space runs low. Nothing to do.`,
    el("button", { class: "btn small", onclick: () => openPane("storage") }, "Storage settings")));
  let thin = null;
  if (h.snapshots.length) {
    thin = el("button", { class: "btn small" }, "Remove snapshots…");
    thin.addEventListener("click", async () => {
      const ok = await confirmBox({ title: "Remove Time Machine's local snapshots?", body: "These are short-term backup copies kept on this Mac. Your backups on the Time Machine disk or network drive are not touched. Once removed, you can't restore files from them. macOS may ask for your admin password.", ok: "Remove snapshots", danger: true });
      if (!ok) return;
      thin.disabled = true; thin.textContent = "Removing…";
      const r = await post("/api/snapshots/thin", { confirm: true });
      toast(r.ok ? `Removed ${r.removed} snapshot(s).` : `Not removed: ${r.error}`, 7000);
      loadHiddenSpace(true);
    });
  }
  box.append(recRow(h.snapshots.length ? "warn" : "good", `Time Machine local snapshots: ${h.snapshots.length}`,
    h.snapshots.length ? `Newest ${h.snapshots[h.snapshots.length - 1]}. They hold space Disk Map can't see.` : "None on this Mac.", thin));
  const o = h.office;
  if (o && o.total > 500 * 1024 ** 2) {
    box.append(el("div", { class: "card" }, el("h3", {}, `Microsoft Office data: ${fmtBytes(o.total)}`),
      el("p", { class: "muted small" }, "Folder UBF8T346G9.Office in ~/Library/Group Containers. Do not move it to the Trash: Outlook, Word and Excel keep your offline mail, settings and add-ins here."),
      ...o.parts.map((x) => el("div", { class: "kv" }, el("span", { class: "muted" }, x.name), el("b", {}, fmtBytes(x.size)))),
      o.outlook > 2 * 1024 ** 3 ? el("div", { class: "muted small mt" },
        el("b", {}, "To shrink Outlook's part safely, inside Outlook: "),
        el("ol", {}, el("li", {}, "Empty Deleted Items and Junk Email (right-click the folder)."),
          el("li", {}, "Search Has attachments, sort by size, delete big emails you don't need (then empty Deleted Items)."),
          el("li", {}, "Microsoft 365 / Exchange / Outlook.com: remove the account and add it again. Mail stays on the server; Outlook downloads a fresh, smaller copy."),
          el("li", {}, "Before step 3, back up any “On My Computer” folders: they live only on this Mac."))) : null));
  }
}

/* ---------- battery & health ---------- */
async function loadHealth(force) {
  const box = $("#health");
  box.innerHTML = "";
  box.append(spinner("Reading battery and disk health…"));
  let r = await api(`/api/health${force ? "?start=1" : ""}`);
  while (r.status === "scanning") { await sleep(700); r = await api("/api/health"); }
  box.innerHTML = "";
  if (r.status === "error") { box.append(el("div", { class: "empty" }, r.error)); return; }
  const h = r.result;
  const card = (title, ...kids) => el("div", { class: "card" }, el("h3", {}, title), ...kids);
  const kv = (k, v, tone) => el("div", { class: "kv" }, el("span", { class: "muted" }, k), el("b", tone ? { style: `color:var(--${tone})` } : {}, v));
  const b = h.battery;
  if (b) {
    const cap = b.capacity_pct, wear = cap == null ? null : cap >= 80 ? "good" : cap >= 70 ? "warn" : "bad";
    const advice = cap == null ? "" : cap >= 80 ? "Battery is healthy." : cap >= 70 ? "Battery is ageing: expect shorter time on battery." : "Battery is worn: Apple recommends a battery service below 80%.";
    box.append(card("Battery",
      kv("Capacity vs new", cap == null ? "–" : `${cap}%`, wear),
      kv("Condition", b.condition || "–", b.condition && b.condition !== "Good" ? "warn" : null),
      kv("Charge cycles", b.cycles == null ? "–" : `${b.cycles} of ~${b.design_cycles}`),
      kv("Full charge", b.full_mah ? `${b.full_mah} mAh (new: ${b.design_mah} mAh)` : "–"),
      kv("Temperature", b.temp_c == null ? "–" : `${b.temp_c} °C`, b.temp_c >= 40 ? "warn" : null),
      kv("Power", b.plugged ? (b.charging ? "Plugged in, charging" : "Plugged in, not charging") : "On battery"),
      el("p", { class: "muted small" }, advice)));
  } else box.append(card("Battery", el("p", { class: "muted" }, "No battery (desktop Mac).")));
  box.append(card("Disk health", ...h.disk.map((d) => kv(`${d.name}${d.size ? " · " + d.size : ""}`, d.smart, d.smart === "Verified" ? "good" : "bad")),
    el("p", { class: "muted small" }, "“Verified” means the disk reports no problems. Anything else: back up now.")));
  box.append(card("Time Machine snapshots on this Mac",
    kv("Local snapshots", String(h.snapshots.length)),
    el("p", { class: "muted small" }, h.snapshots.length ? `Newest: ${h.snapshots[h.snapshots.length - 1]}. macOS deletes these by itself when space runs low, and they count as “purgeable” space.` : "None. Nothing hidden here.")));
  const th = h.thermal || {};
  box.append(card("Heat & power mode",
    kv("CPU speed limit", `${th.speed_limit ?? 100}%`, th.throttled ? "bad" : "good"),
    kv("Low Power Mode", th.low_power ? "On (slower, saves battery)" : "Off", th.low_power ? "warn" : null),
    el("p", { class: "muted small" }, th.throttled ? "macOS is slowing the Mac down to cool it. Keep vents clear, use a hard surface, quit heavy apps." : "No heat slow-down recorded."),
    el("button", { class: "btn small", onclick: () => openPane("battery") }, "Battery settings")));
  const top = h.energy.slice(0, 8);
  box.append(card("Using the most energy now",
    ...(top.length ? top.map((e) => kv(e.name, e.power.toFixed(1))) : [el("p", { class: "muted" }, "Nothing busy right now.")]),
    el("p", { class: "muted small" }, "Energy impact as macOS measures it (higher = drains the battery faster). Quit heavy apps in Free Memory.")));
}
$("#health-refresh").addEventListener("click", () => loadHealth(true));

/* ---------- history ---------- */
async function loadHistory() {
  const h = await api("/api/history");
  const box = $("#history");
  box.innerHTML = "";
  if (!h.length) { box.append(el("div", { class: "empty" }, "No cleanups yet.")); return; }
  for (const run of h) {
    const left = run.items.filter((i) => !i.restored && !i.purged);
    const allBtn = left.length ? el("button", { class: "btn small", type: "button", onclick: (e) => { e.preventDefault(); putBack(run, null, allBtn); } }, `Put back all (${left.length})`) : el("span", { class: "tag ok" }, "all put back");
    box.append(el("details", { class: "hist" },
      el("summary", {}, el("span", {}, fmtDate(run.time), run.auto ? el("span", { class: "tag ok" }, "auto") : null),
        el("span", { class: "row-actions" }, `${run.items.length} items · ${fmtBytes(run.freed)}`, allBtn)),
      el("ul", {}, run.items.map((i) => {
        const b = i.restored ? el("span", { class: "tag ok" }, "put back")
          : i.purged ? el("span", { class: "tag" }, "deleted")
          : el("button", { class: "btn small", type: "button", onclick: () => putBack(run, i.path, b) }, "Put back");
        return el("li", { class: "hist-item" }, el("span", {}, `${i.path} (${fmtBytes(i.size)})`), b);
      }))));
  }
}
async function putBack(run, path, btn) {
  btn.disabled = true; btn.textContent = "Putting back…";
  let r;
  try { r = await post("/api/restore", { time: run.time, path }); } catch (e) { toast(e.message, 7000); loadHistory(); return; }
  if (r.failed.length) toast(`${r.restored.length} put back. ${r.failed.length} could not: ${r.failed[0].error}`, 9000);
  else toast(`${r.restored.length} item${r.restored.length === 1 ? "" : "s"} put back where ${r.restored.length === 1 ? "it was" : "they were"}.`);
  for (const k of Object.keys(state.scans)) delete state.scans[k];  // scans are stale now
  updatePills(); loadHistory(); refreshTrash();
}

/* ---------- settings ---------- */
async function loadSettings() {
  const s = await api("/api/settings");
  $("#ac-on").checked = s.autoclean;
  $("#ac-days").value = String(s.autoclean_days);
  $("#al-cpu").checked = s.alert_cpu; $("#al-restart").checked = s.alert_restart; $("#al-weekly").checked = s.alert_weekly;
  $("#ac-last").textContent = s.last_autoclean ? `Last auto-clean: ${fmtDate(s.last_autoclean)}` : "Auto-clean hasn't run yet.";
}
$("#ac-on").addEventListener("change", async (e) => { await post("/api/settings", { autoclean: e.target.checked }); toast(e.target.checked ? "Auto-clean on." : "Auto-clean off."); loadSettings(); });
for (const [id, key] of [["#al-cpu", "alert_cpu"], ["#al-restart", "alert_restart"], ["#al-weekly", "alert_weekly"]])
  $(id).addEventListener("change", async (e) => { await post("/api/settings", { [key]: e.target.checked }); toast(e.target.checked ? "Alert on." : "Alert off."); });
$("#ac-days").addEventListener("change", async (e) => { await post("/api/settings", { autoclean_days: Number(e.target.value) }); loadSettings(); });
$("#ac-run").addEventListener("click", async () => {
  const ok = await confirmBox({ title: "Run auto-clean now?", body: "Moves the safe, pre-selected caches and logs (of apps that aren't running) to the Trash.", ok: "Run now" });
  if (!ok) return;
  toast("Auto-clean running…", 120000);
  const r = await post("/api/autoclean/run");
  toast(`Auto-clean moved ${r.moved.length} items · ${fmtBytes(r.freed)} to the Trash.`, 7000);
  loadSettings(); refreshTrash();
});

/* ---------- start ---------- */
// Deep links from the menu-bar widget: #smart, #trash, … and #scan (open Quick Scan and run it).
function routeHash() {
  const h = location.hash.slice(1);
  if (h === "scan") { show("smart"); if (!$("#smart-btn").disabled) $("#smart-btn").click(); }
  else if (PAGES.includes(h) || h in CATS) show(h);
}
window.addEventListener("hashchange", routeHash);
routeHash();
refreshStats();
refreshTrash().then(() => state.view === "dashboard" && state.stats && renderRecs(state.stats));
loadDiskChart();
setInterval(refreshStats, 2000);
setInterval(refreshTrash, 30000);
