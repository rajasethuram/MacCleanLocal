"use strict";

const TOKEN = document.querySelector('meta[name="api-token"]').content;
const $ = (s) => document.querySelector(s);
const native = (msg) => {
  // Inside the menu-bar app this goes to Swift; in a normal browser fall back to links.
  if (window.webkit?.messageHandlers?.native) window.webkit.messageHandlers.native.postMessage(msg);
  else if (msg.type === "open") window.open(`/#${msg.hash || ""}`, "_blank");
};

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
const color = (p, warn, bad) => (p >= bad ? "var(--bad)" : p >= warn ? "var(--warn)" : "var(--good)");
function ring(pct, stroke) {
  const r = 34, c = 2 * Math.PI * r, v = Math.max(0, Math.min(100, pct || 0));
  return `<svg viewBox="0 0 84 84"><circle cx="42" cy="42" r="${r}" fill="none" stroke="var(--track)" stroke-width="8"/>
    <circle cx="42" cy="42" r="${r}" fill="none" stroke="${stroke}" stroke-width="8" stroke-linecap="round"
      stroke-dasharray="${(c * v) / 100} ${c}" transform="rotate(-90 42 42)" style="transition:stroke-dasharray .5s"/>
    <text x="42" y="49" text-anchor="middle">${pct == null ? "–" : Math.round(pct) + "%"}</text></svg>`;
}
function tile(id, pct, stroke, sub) {
  $(`${id} .ring`).innerHTML = ring(pct, stroke);
  $(`${id} .dot`).style.background = stroke;
  $(`${id} .t-sub`).textContent = sub;
}

let trash = null;
async function refreshTrash() {
  try {
    const r = await fetch("/api/trash", { headers: { "X-Token": TOKEN } });
    if (r.ok) trash = await r.json();
  } catch (e) { /* ignore */ }
}

function recommendation(s) {
  const d = s.disk, m = s.memory;
  if (trash && trash.moved_by_us > 1024 ** 3) return { t: `${fmtBytes(trash.moved_by_us)} waiting in the Trash`, b: "Cleaned items free space only after the Trash is emptied.", action: "trash" };
  if (s.restart?.advise) return { t: "Restart to speed up", b: `Your Mac is ${s.restart.reason}. A restart clears memory and swap.`, action: "speed" };
  if (d.percent >= 85) return { t: `Disk is ${Math.round(d.percent)}% full`, b: `Only ${fmtBytes(d.free)} free. Run Quick Scan to clear caches and old files.` };
  if (m.swap_total && m.swap_used / m.swap_total > 0.7) return { t: `Swap is ${fmtBytes(m.swap_used)}`, b: "Memory pressure is high. Quit heavy apps or restart." };
  if (s.uptime > 7 * 86400) return { t: `Up for ${fmtUptime(s.uptime)}`, b: "A restart clears swap and stuck processes." };
  return { t: "All good", b: "Nothing needs attention right now." };
}

async function drawStats() {
  let s;
  try {
    const r = await fetch("/api/stats", { headers: { "X-Token": TOKEN } });
    if (r.status === 403) { location.reload(); return; }  // server restarted: reload to get its new token
    if (!r.ok) throw new Error(r.status);
    s = await r.json();
  } catch (e) {
    $("#rec").innerHTML = '<div class="rec-title">Server not reachable</div><div class="rec-body">Reopen the widget to restart it.</div>';
    return;
  }
  const m = s.memory, d = s.disk, b = s.battery;
  tile("#t-cpu", s.cpu, "var(--cool)", `${s.cores} cores`);
  tile("#t-mem", m.percent, color(m.percent, 75, 90), fmtBytes(m.used));
  tile("#t-disk", d.percent, color(d.percent, 80, 90), `${fmtBytes(d.free)} free`);
  if (b) tile("#t-batt", b.percent, b.percent <= 20 ? "var(--bad)" : "var(--good)", b.state);
  else tile("#t-batt", null, "var(--good)", "No battery");
  $("#s-down").textContent = `${fmtBytes(s.network.down)}/s`;
  $("#s-up").textContent = `${fmtBytes(s.network.up)}/s`;
  $("#s-up-time").textContent = fmtUptime(s.uptime);
  $("#s-swap").textContent = fmtBytes(m.swap_used);
  const rec = recommendation(s);
  const box = $("#rec");
  box.innerHTML = "";
  const t = document.createElement("div"); t.className = "rec-title"; t.textContent = rec.t;
  const bd = document.createElement("div"); bd.className = "rec-body"; bd.textContent = rec.b;
  box.append(t, bd);
  const free = $("#free");
  if (!free.dataset.armed) free.textContent = rec.action === "trash" ? "Delete cleaned items" : rec.action === "speed" ? "Speed Up" : "Free Up Space";
  free.dataset.action = rec.action || "scan";
  const h = Math.ceil(document.querySelector(".w").getBoundingClientRect().height);
  if (h !== drawStats.lastH) { drawStats.lastH = h; native({ type: "size", h }); }
}

$("#free").addEventListener("click", async () => {
  const b = $("#free");
  if (b.dataset.action === "speed") { native({ type: "open", hash: "speed" }); return; }
  if (b.dataset.action !== "trash") { native({ type: "open", hash: "scan" }); return; }
  if (!b.dataset.armed) {  // two clicks: emptying the Trash is permanent
    b.dataset.armed = "1";
    b.textContent = "Click again: delete permanently";
    b.classList.add("danger");
    setTimeout(() => { delete b.dataset.armed; b.classList.remove("danger"); drawStats(); }, 4000);
    return;
  }
  delete b.dataset.armed;
  b.classList.remove("danger");
  b.disabled = true;
  b.textContent = "Emptying…";
  try {
    const r = await fetch("/api/trash/empty", { method: "POST", headers: { "X-Token": TOKEN, "Content-Type": "application/json" }, body: JSON.stringify({ confirm: true }) });
    const j = await r.json();
    b.textContent = j.ok ? `Freed ${fmtBytes(j.freed)}` : "Couldn't empty";
  } catch (e) { b.textContent = "Couldn't empty"; }
  await refreshTrash();
  setTimeout(() => { b.disabled = false; drawStats(); }, 2500);
});
$("#open").addEventListener("click", () => native({ type: "open", hash: "dashboard" }));
$("#quit").addEventListener("click", () => native({ type: "quit" }));

// Stats draw right away; the Trash count (slower, asks Finder) arrives separately and never blocks them.
window.refresh = () => { drawStats(); refreshTrash().then(drawStats); }; // called each time the popover opens
window.refresh();
setInterval(refreshTrash, 30000);
setInterval(drawStats, 2000);  // popovers report "hidden" to WebKit, so don't gate on visibility
