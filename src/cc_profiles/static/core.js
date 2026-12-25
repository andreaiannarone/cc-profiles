// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Andrea Iannarone
// The page's state, helpers, modal and data loading. Loaded first: the other files use these.

const S = { tab: "projects", profiles: [], projects: [], remotes: null, filter: "issues", q: "",
            mem: { profile: null, project: null, all: false, q: "", list: null, file: null, projects: [] },
            conv: { profile: null, project: null, projects: [], list: null, session: null, view: null, q: "" },
            health: null, route: null, plug: { profile: null, data: null, error: null }, ext: { profile: null, skills: null, agents: null, agent: null, commands: null, cmd: null, mcp: null, conn: null, error: null, skill: null, content: "", files: [], q: "" } };

// ---------- helpers ----------
/** @type {(s: string, el?: ParentNode) => any} */
const $ = (s, el = document) => el.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const label = id => id === "shared" ? "All profiles" : (S.profiles.find(p => p.id === id)?.label || id);
// a project that needs fixing: a missing folder or the wrong profile; "not assigned" is only a note
const isProblem = r => r.issues.some(i => i.kind !== "unclassified");
const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;
// While a panel loads: the logo's two mascots hopping in turn (class spinner too, for code that waits for it to go)
const LOADER = `<span class="spinner loader">${$("header .logo").outerHTML}</span>`;
function badge(id) {
  if (!id) return `<span class="badge b-none">unassigned</span>`;
  if (id === "shared") return `<span class="badge b-shared">All profiles</span>`;
  const i = S.profiles.findIndex(p => p.id === id);
  return `<span class="badge ${i < 0 ? "b-none" : "b-p" + (i % 6)}">${esc(label(id))}</span>`;
}
const basename = p => (p || "").replace(/\/+$/, "").split("/").pop();

async function api(path, body) {
  const r = await fetch(path, { method: body ? "POST" : "GET",
    headers: { "X-Token": TOKEN, ...(body ? { "Content-Type": "application/json" } : {}) },
    body: body ? JSON.stringify(body) : undefined });
  const j = await r.json().catch(() => ({ error: "Invalid response from the server" }));
  // Python was updated under the server: it restarts with the new one, the page reloads
  if (!r.ok && j.restarting) waitForRestart("Python was updated after cc-profiles started. The page reloads as soon as it answers again.");
  if (!r.ok) throw new Error(j.error || r.statusText);
  return j;
}
// The server is starting again (after an update, or with a new Python): wait for it, then reload
let restartShown = false;
async function waitForRestart(hint) {
  if (restartShown) return;
  restartShown = true;
  const bg = document.createElement("div"); bg.className = "modal-bg";
  bg.innerHTML = `<div class="modal" role="dialog" aria-modal="true" aria-label="Restarting" tabindex="-1"><h2>${LOADER} Restarting cc-profiles…</h2><div class="hint" aria-live="polite">${esc(hint)}</div></div>`;
  document.body.append(bg);
  $(".modal", bg).focus();  // nothing to click: the dialog itself, so a screen reader enters it
  await new Promise(res => setTimeout(res, 1500));
  for (let i = 0; i < 60; i++) {  // up to a minute
    try { if ((await fetch("/", { cache: "no-store" })).ok) return location.reload(); } catch {}
    await new Promise(res => setTimeout(res, 1000));
  }
  bg.querySelector(".hint").textContent = "cc-profiles did not come back: start it again with cc-profiles open.";
}
// action: { label, run, title?, detail?, undo? } adds a button (detail: the message's tooltip, the backup's
// path). Every toast has an icon and a close button. It stays while the pointer or the focus is on it.
const TOAST_ICON = {
  ok: '<svg class="ticon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="10"/><path d="m8.5 12.5 2.5 2.5 4.5-5"/></svg>',
  err: '<svg class="ticon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="10"/><path d="M12 7.5v5.5"/><path d="M12 16.5h.01"/></svg>',
  close: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M7 7l10 10M17 7 7 17"/></svg>' };
// Only the last operation has Undo: a new one takes the toasts with Undo of the older ones away, so a
// toast kept on screen by the pointer can never undo something else than what the newest one says.
function toast(msg, sub, err, action) {
  if (action?.undo) document.querySelectorAll("#toasts .toast[data-undo]").forEach(x => x.remove());
  const t = document.createElement("div");
  t.className = "toast" + (err ? " err" : "") + (action ? " act" : "");
  if (action?.undo) t.dataset.undo = "1";
  if (err) t.setAttribute("role", "alert");  // the rest is read by #toasts, a polite live region
  t.innerHTML = `${err ? TOAST_ICON.err : TOAST_ICON.ok}<div class="tmsg"${action?.detail ? ` title="${esc(action.detail)}"` : ""}>${esc(msg)}${sub ? `<small>${esc(sub)}</small>` : ""}</div>`
    + (action ? `<button class="tact"${action.title ? ` title="${esc(action.title)}${action.undo ? " (U)" : ""}" aria-label="${esc(action.title)}"` : ""}${action.undo ? ` aria-keyshortcuts="U"` : ""}>${esc(action.label)}</button>` : "")
    + `<button class="tclose" aria-label="Close">${TOAST_ICON.close}</button>`;
  if (action) $(".tact", t).onclick = () => { t.remove(); action.run(); };
  $(".tclose", t).onclick = () => t.remove();
  $("#toasts").append(t);
  // the bar at the bottom (.toast::after) fills in the same time, and starts again with the timer
  const time = err ? 6000 : action ? 7000 : 3500;
  t.style.setProperty("--time", time + "ms");
  let timer;
  const hold = () => { clearTimeout(timer); t.classList.add("held"); };
  const wait = () => { hold(); void t.offsetWidth; t.classList.remove("held"); timer = setTimeout(() => t.remove(), time); };
  t.addEventListener("mouseenter", hold); t.addEventListener("mouseleave", wait);
  t.addEventListener("focusin", hold); t.addEventListener("focusout", wait);
  wait();
}
// An operation's result, with Undo when it wrote a backup: Undo restores it, like Backups → Restore
async function run(fn) {
  try {
    const r = await fn();
    if (r?.message) toast(r.message, "", false, r.backup ? { detail: "Backup: " + r.backup,
      label: "Undo", title: r.backup_title ? "Undo " + r.backup_title : "",
      undo: true, run: () => undoBackup(r.backup, r.backup_title) } : undefined);
    return r;
  } catch (e) { toast(e.message, "", true); throw e; }
}
// The operations done after backup b and not undone yet (restores excluded): undoing b first may
// put back files they changed since. Backups → Restore and Undo both warn about them.
function newerOperations(list, b) {
  return list.filter(x => x.created > b.created && x.restorable && !x.title.startsWith("Before restoring"));
}
function newerWarning(newer) {
  return newer.length ? `<span class="issue">${plural(newer.length, "newer operation has", "newer operations have")} not been undone yet (${newer.slice(0, 3).map(x => esc(x.title)).join(" · ")}${newer.length > 3 ? "…" : ""}). If they touched the same files, undo them first, newest first.</span>` : "";
}
async function undoBackup(backup, title) {
  const name = backup.split("/").pop();
  // something else may have been done since this toast appeared, here, in another tab or by cc-profiles
  const list = await api("/api/backups").catch(() => []), b = list.find(x => x.name === name);
  const newer = b ? newerOperations(list, b) : [];
  if (newer.length && !(await confirmBox(`Undo ${title || "this operation"}?`,
    `<b>${esc(title || name)}</b> is not the last operation.<br><br>${newerWarning(newer)}`, "Undo anyway"))) return;
  const r = await run(() => api("/api/backups/restore", { name })).catch(() => null);
  if (r?.problems?.length) toast("Steps not restored: " + r.problems.slice(0, 3).join(" · "), "", true);
  if (r) await reloadTab();
}

// ---------- modal ----------
// Keyboard focus in dialogs: Tab and Shift+Tab go round inside the box, and on close the focus
// goes back to the button that opened it (found again by its data-* if the list was drawn again)
// Only the dialog opened last answers Esc and Tab: one opened from another (What's new from About,
// a confirmation over a dialog) closes alone, and Tab stays inside it.
function onTop(bg) {
  const open = document.querySelectorAll(".modal-bg, .drawer-bg");
  return open[open.length - 1] === bg;
}
function trapTab(e, box) {
  if (e.key !== "Tab") return;
  const all = [...box.querySelectorAll('button, a[href], input, select, textarea, [tabindex]:not([tabindex="-1"])')]
    .filter(el => !el.disabled && el.getClientRects().length);
  if (!all.length) return;
  const first = all[0], last = all[all.length - 1];
  if (e.shiftKey && (document.activeElement === first || !box.contains(document.activeElement))) { e.preventDefault(); last.focus(); }
  else if (!e.shiftKey && (document.activeElement === last || !box.contains(document.activeElement))) { e.preventDefault(); first.focus(); }
}
function refocus(el) {
  if (!el || el === document.body) return;
  if (el.isConnected) return el.focus();
  const attrs = [...el.attributes].filter(a => a.name.startsWith("data-") || a.name === "id");
  if (!attrs.length) return;
  document.querySelector(el.tagName + attrs.map(a => `[${a.name}="${CSS.escape(a.value)}"]`).join(""))?.focus();
}
function modal({ title, sub, body = "", actions = [], cancel = "Cancel" }) {
  return new Promise(resolve => {
    const bg = document.createElement("div");
    bg.className = "modal-bg";
    bg.innerHTML = `<div class="modal" role="dialog" aria-modal="true" aria-label="${esc(title)}">
      <h2>${esc(title)}</h2>${sub ? `<div class="hint">${sub}</div>` : ""}
      <div class="body">${body}</div>
      <div class="foot">${actions.map((a, i) => a.label ? `<button class="btn ${a.kind || ""}" data-i="${i}">${esc(a.label)}</button>` : "").join("")}
        <button class="btn" data-close>${esc(cancel)}</button></div></div>`;
    const back = document.activeElement;
    const close = v => { bg.remove(); document.removeEventListener("keydown", onKey); resolve(v); setTimeout(() => { if (!$(".modal-bg")) refocus(back); }); };  // unless another dialog opened
    const onKey = e => { if (!onTop(bg)) return; if (e.key === "Escape") close(null); else trapTab(e, $(".modal", bg)); };
    document.addEventListener("keydown", onKey);
    bg.addEventListener("click", e => {
      if (e.target === bg || /** @type {Element} */ (e.target).hasAttribute("data-close")) return close(null);
      const i = e.target.closest("[data-i]")?.dataset.i;
      if (i !== undefined) close({ action: actions[i].value, el: bg });
      const pick = e.target.closest("[data-pick]");
      if (pick) { const inp = $("input.text", bg); if (inp) { inp.value = pick.dataset.pick; inp.focus(); } }
    });
    document.body.append(bg);
    ($("input, select", bg) || $("[data-i]", bg) || $("[data-close]", bg))?.focus();  // a dialog with only text: its Close
  });
}
// Cancel in an editor: enabled once something changes, it puts back what was last saved
function bindCancel(btn, reset) {
  if (!btn) return;
  const box = btn.closest(".editor");
  const on = () => { btn.disabled = false; };
  box.addEventListener("input", on); box.addEventListener("change", on);
  btn.onclick = () => { reset(); btn.disabled = true; };
}
async function confirmBox(title, sub, okLabel = "Confirm", kind = "primary") {
  const r = await modal({ title, sub, actions: [{ label: okLabel, kind, value: true }] });
  return !!r;
}

// ---------- data ----------
async function loadProfiles() {
  S.profiles = await api("/api/profiles");
  $("#profiles").innerHTML = S.profiles.map(p => `
    <div class="pcard">
      <div class="top"><span class="name">${esc(p.label)}</span>${badge(p.id)}
        ${p.active ? `<span class="live" title="A conversation was written in the last 2 minutes">session open</span>` : ""}</div>
      <div class="acct${p.email ? "" : " none"}">${p.email ? `Signed in as <b>${esc(p.email)}</b>` : "Not signed in"}</div>${p.github ? `<div class="acct">GitHub as <b>${esc(p.github)}</b></div>` : ""}
      <div class="meta"><code>${esc(p.command)}</code> · <code>${esc(p.dir)}</code></div>
      <div class="nums">${[[p.conv, "conversations", "conv."], [p.projects, "projects", "proj."], [p.memories, "memories", "mem."]].map(([n, l, s]) =>
        `<div><b>${n}</b><span><span class="l">${l}</span><span class="s" aria-hidden="true">${s}</span></span></div>`).join("")}</div>
    </div>`).join("") + `<button class="pcard add" data-newprofile>+ New profile</button>`;
}
async function loadProjects() {
  S.projects = await api("/api/projects");
  const n = S.projects.filter(isProblem).length;
  const c = $("#cnt-projects"); c.hidden = !n; c.textContent = n; syncNav();
}
async function refresh() { await Promise.all([loadProfiles(), loadProjects()]); render(); }
// Folders are renamed and sessions run outside the page: when the tab or the window comes back,
// read the profiles and the projects again, and redraw only what changed. Never under a dialog.
let syncedAt = Date.now(), syncing = false;
async function syncOnReturn() {
  if (document.hidden || syncing || Date.now() - syncedAt < 2000 || $(".modal-bg")) return;
  syncing = true;
  try {
    const before = JSON.stringify(S.projects);
    await Promise.all([loadProfiles(), loadProjects()]);
    if ($(".modal-bg")) return;
    const changed = JSON.stringify(S.projects) !== before;
    if (S.tab === "projects" && changed) {
      const q = document.activeElement?.id === "q" ? $("#q").selectionStart : null;
      renderProjects();
      if (q !== null) { $("#q").focus(); $("#q").setSelectionRange(q, q); }
    }
    if (S.tab === "health" && S.health) await loadHealth(false, true);
    else if (changed) S.health = null;  // checked again when the tab opens
  } catch {} finally { syncing = false; syncedAt = Date.now(); }
}
document.addEventListener("visibilitychange", syncOnReturn);
window.addEventListener("focus", syncOnReturn);
