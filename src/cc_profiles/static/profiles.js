// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Andrea Iannarone
// Profiles and sharing, a GitHub account per profile, profile by folder.

// ---------- profiles and sharing ----------
// After a change the tab is redrawn in place: the loader only shows the first time, and the page
// keeps its scroll position, as in Settings.
async function loadSharing() {
  if (!S.sharing) renderSharing();
  const [sharing, shell, github, accounts, remotes] = await Promise.all([api("/api/sharing"), api("/api/shell").catch(() => null),
    api("/api/github").catch(() => null), api("/api/accounts").catch(() => null), api("/api/remotes").catch(() => null)]);
  S.sharing = sharing; S.shell = shell; S.github = github; S.accounts = accounts; S.remotes = remotes;
  const y = window.scrollY;
  renderSharing();
  window.scrollTo(0, y);
  loadQuotas();
}

// ---------- the claude.ai accounts and their plan's usage limits ----------
// One card per account, above the profiles, with the profiles signed in to it. The limits are
// asked after the cards are on screen, with a profile whose sign-in works (the server keeps
// each account's answer for 5 minutes); each card is filled as its answer arrives.
S.quota = {};
const SIGN_IN = { ok: "", refresh: "", signed_out: "signed out: log in again with /login", none: "" };
const monthYear = iso => iso ? new Date(iso).toLocaleDateString("en-US", { month: "short", year: "numeric" }) : "";
function accountsHtml() {
  const a = S.accounts;
  if (!a || !a.accounts.length) return "";
  const card = c => {
    const org = c.organization && !/'s Organization$/.test(c.organization) ? c.organization : "";
    const facts = [c.since && `Member since ${monthYear(c.since)}`, c.subscribed && `subscribed since ${monthYear(c.subscribed)}`,
      c.extra_usage === true ? "extra usage on" : c.extra_usage === false ? "extra usage off" : ""].filter(Boolean);
    const who = [c.name ? esc(c.email) : "", org && esc(org), c.role && esc(c.role)].filter(Boolean).join(" · ");
    return `<div class="hcard acard"><div class="ahead"><h2>${esc(c.name || c.email)} ${c.plan ? `<span class="badge b-none">${esc(c.plan)}</span>` : ""}</h2>
      ${who ? `<span class="hint">${who}</span>` : ""}</div>
      ${c.quota_profile ? quotaHtml(c.quota_profile) : ""}
      ${switchHtml(c.quota_profile)}
      <div class="afoot"><span class="aprofs"><span class="hint">Used by</span>${c.profiles.map(x => `<span class="aprof${SIGN_IN[x.sign_in] ? " off" : ""}">${badge(x.id)}${SIGN_IN[x.sign_in] ? ` <span>${esc(SIGN_IN[x.sign_in])}</span>` : ""}</span>`).join("")}</span>
        ${facts.length ? `<span class="m">${esc(facts.join(" · "))}</span>` : ""}
        ${c.quota_profile ? quotaCheckHtml(c.quota_profile) : ""}</div></div>`;
  };
  return `<div class="section-title">Claude accounts</div>
    <div class="health accounts">${a.accounts.map(card).join("")}</div>
    ${a.not_signed_in.length ? `<div class="hint" style="margin-top:8px">Not signed in to claude.ai: ${a.not_signed_in.map(esc).join(", ")}</div>` : ""}`;
}
function loadQuotas(only, fresh) {
  for (const c of (S.accounts?.accounts || []).filter(c => c.quota_profile && (!only || c.quota_profile === only))) {
    const id = c.quota_profile;
    api(`/api/quota?profile=${encodeURIComponent(id)}${fresh ? "&fresh=1" : ""}`)
      .catch(e => ({ state: "error", message: e.message }))
      .then(q => {
        S.quota[id] = q;
        redrawQuota(id);
        if (q?.state === "ok" && q.limits.some(l => l.percent >= quotaWarn())) loadSwitch().then(() => warnQuota(c, q));
        // under the line now: the server says again where every other account should go on (this one may have room now)
        else if (S.qswitch?.accounts.length) loadSwitch();
      });
  }
}
// Near the limit: the profile to go on in, picked by the server with the strategy chosen in the
// About panel (most left, weekly reset first, profile order). Nothing switches by itself: each
// profile keeps its own sign-in, and the card says which one to start Claude Code in.
S.qswitch = null;
S.qprefs = null;
const quotaWarn = () => S.qprefs?.warn || 90;
async function loadQuotaPrefs() { try { S.qprefs = await api("/api/quota/prefs"); } catch {} }
async function loadSwitch() {
  try { S.qswitch = await api("/api/quota/switch"); S.qprefs = S.qswitch; } catch { return; }
  for (const a of S.accounts?.accounts || []) redrawSwitch(a.quota_profile);
}
// by the account's own profile (quota_profile): one email can be two accounts, personal and a Team organization
const switchFor = key => key ? S.qswitch?.accounts.find(a => a.key === key) : undefined;
const limitName = l => l.label === "5 h" ? "5-hour" : l.label.toLowerCase();
function switchHtml(key) {
  const s = switchFor(key);
  if (!s) return `<div class="qswitch" data-qswitch="${esc(key || "")}" hidden></div>`;
  const near = s.near.map(l => `${l.percent}% of the ${limitName(l)} limit`).join(", ");
  const to = s.to;
  return `<div class="qswitch" data-qswitch="${esc(key)}"><span class="qnear">${esc(near)} used.</span>
    ${to ? `Go on in ${badge(to.profile)} <span class="hint">${esc(to.name || to.email)} · ${to.used}% used</span>
      ${to.command ? `<code>${esc(to.command)}</code> <button class="btn small" data-qcopy="${esc(to.command)}">Copy command</button>` : ""}`
      : `<span class="hint">No other account has room under ${S.qswitch.warn}%.</span>`}</div>`;
}
function redrawSwitch(key) {
  document.querySelectorAll(".qswitch").forEach(el => { if (key && el.dataset.qswitch === key) el.outerHTML = switchHtml(key); });
}
document.addEventListener("click", async e => {
  const b = e.target.closest("[data-qcopy]");
  if (!b) return;
  try { await navigator.clipboard.writeText(b.dataset.qcopy); b.textContent = "Copied"; setTimeout(() => { b.textContent = "Copy command"; }, 1500); }
  catch { toast("Could not copy: select the command and copy it", "", true); }
});
// Near the end of a limit: a toast once per limit and reset, from any tab. The page checks at start
// and every 15 minutes (the server asks claude.ai at most every 5); the Mac app sends a notification
// of its own instead, also with the window closed.
async function watchQuotas() {
  await loadQuotaPrefs();  // every time: Undo, a restore or another window may have changed Warn at
  try { S.accounts = await api("/api/accounts"); } catch { return; }
  loadQuotas();
}
function warnQuota(c, q) {
  if (IN_APP || q?.state !== "ok") return;
  let told = [];
  try { told = JSON.parse(localStorage.getItem("cc-profiles.quota-warned") || "[]"); } catch {}
  const to = switchFor(c.quota_profile)?.to;
  for (const l of q.limits.filter(l => l.percent >= quotaWarn())) {
    const key = `${c.email}|${l.label}|${l.resets_at || ""}`;
    if (told.includes(key)) continue;
    told.push(key);
    const go = to ? `go on in ${to.label} (${to.used}% used)` : "see the Profiles tab";
    toast(`${c.name || c.email}: ${l.percent}% of the ${limitName(l)} limit used`, `${resetText(l.resets_at) || "resets later"} · ${go}`, false,
      to?.command ? { label: "Copy command", title: `Copy ${to.command}`, run: () => navigator.clipboard.writeText(to.command).catch(() => {}) } : undefined);
  }
  try { localStorage.setItem("cc-profiles.quota-warned", JSON.stringify(told.slice(-50))); } catch {}
}
// Refresh on a card: ask claude.ai again instead of the answer kept for 5 minutes
document.addEventListener("click", e => {
  const b = e.target.closest("[data-qrefresh]");
  if (!b) return;
  const id = b.dataset.qrefresh;
  delete S.quota[id];
  redrawQuota(id);
  loadQuotas(id, true);
});
function signInIssue(id) {
  const x = S.accounts?.accounts.flatMap(c => c.profiles).find(y => y.id === id);
  return x && SIGN_IN[x.sign_in] ? ` <span class="issue">· ${esc(SIGN_IN[x.sign_in])}</span>` : "";
}
function resetText(iso) {
  if (!iso) return "";
  const d = new Date(iso), now = new Date();
  const time = d.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
  if (d.toDateString() === now.toDateString()) return `resets at ${time}`;
  if (d.getTime() - now.getTime() < 6 * 86400e3) return `resets ${d.toLocaleDateString("en-US", { weekday: "short" })} ${time}`;
  return `resets ${d.toLocaleDateString("en-US", { month: "short", day: "numeric" })}`;
}
// Used or left, picked in the About panel and kept in localStorage, per browser. The colour
// follows what is used either way: little left is violet, then red.
const QUOTA_MODES = [["used", "Used"], ["left", "Left"]];
const quotaMode = () => { try { return localStorage.getItem("cc-profiles.quota") === "left" ? "left" : "used"; } catch { return "used"; } };
const quotaButtons = () => QUOTA_MODES.map(([k, l]) =>
  `<button data-quota-set="${k}" class="${quotaMode() === k ? "on" : ""}" aria-pressed="${quotaMode() === k}">${l}</button>`).join("");
function bindQuotaMode(seg) {
  seg.onclick = e => {
    const b = e.target.closest("[data-quota-set]");
    if (!b) return;
    try { localStorage.setItem("cc-profiles.quota", b.dataset.quotaSet); } catch {}
    seg.innerHTML = quotaButtons(); $("button.on", seg)?.focus();
    document.querySelectorAll("[data-quota]").forEach(el => redrawQuota(el.dataset.quota));
  };
}
// About → Near the limit: the warning line and the strategy, kept in config.json for the Mac app too
async function renderQuotaPrefs(box) {
  if (!S.qprefs) await loadQuotaPrefs();
  const p = S.qprefs;
  if (!p || !box) return;
  box.innerHTML = `<div class="upd"><label class="dl" for="ab-qwarn">Warn at</label>
    <select id="ab-qwarn">${p.choices.map(v => `<option value="${v}"${v === p.warn ? " selected" : ""}>${v} %</option>`).join("")}</select>
    <span class="hint">of a plan limit, once per limit and reset</span></div>
    <div class="upd"><span class="dl" id="ab-qstrat-l">Then go on in</span>
    <div class="seg small" id="ab-qstrat" role="group" aria-labelledby="ab-qstrat-l">${p.strategies.map(([k, l]) =>
      `<button data-qstrat="${k}" class="${k === p.strategy ? "on" : ""}" aria-pressed="${k === p.strategy}">${esc(l)}</button>`).join("")}</div></div>`;
  const save = async body => {
    try { S.qprefs = await run(() => api("/api/quota/prefs", body)); } catch {}
    renderQuotaPrefs(box);
    if (S.accounts) { S.qswitch = null; loadQuotas(); }
  };
  /** @type {HTMLSelectElement} */ ($("#ab-qwarn", box)).onchange = e => save({ warn: Number(/** @type {HTMLSelectElement} */ (e.target).value) });
  $("#ab-qstrat", box).onclick = e => { const b = e.target.closest("[data-qstrat]"); if (b && !b.classList.contains("on")) save({ strategy: b.dataset.qstrat }); };
}
function redrawQuota(id) {
  document.querySelectorAll(`[data-quota="${id}"]`).forEach(el => { el.outerHTML = quotaHtml(id); });
  document.querySelectorAll(`[data-qcheck="${id}"]`).forEach(el => { el.outerHTML = quotaCheckHtml(id); });
}
// when the limits were asked, with Refresh: at the end of the card's last line
function quotaCheckHtml(id) {
  const q = S.quota[id];
  if (q?.state !== "ok") return `<span class="qcheck" data-qcheck="${id}"></span>`;
  const checked = q.checked ? new Date(q.checked * 1000).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" }) : "";
  return `<span class="qcheck" data-qcheck="${id}"><span class="hint">${checked ? `Checked at ${checked}` : ""}</span>
    <button class="btn small" data-qrefresh="${id}" title="Ask claude.ai again">Refresh</button></span>`;
}
function quotaHtml(id) {
  const q = S.quota[id];
  if (!q) return `<div class="quota hint" data-quota="${id}">Checking the plan's limits…</div>`;
  const refresh = `<button class="btn small" data-qrefresh="${id}" title="Ask claude.ai again">Refresh</button>`;
  if (q.state !== "ok") return `<div class="quota hint" data-quota="${id}">${esc(q.message)} ${q.state === "error" || q.state === "expired" ? refresh : ""}</div>`;
  return `<div class="quota" data-quota="${id}">${q.limits.map(l => {
    const used = Math.min(100, Math.max(0, l.percent)), level = used >= quotaWarn() ? " high" : used >= quotaWarn() - 15 ? " mid" : "";
    const left = quotaMode() === "left", pc = left ? 100 - used : used;
    return `<div class="qrow${level}"><span class="ql">${esc(l.label)}</span>
      <span class="qbar" role="meter" aria-label="${esc(l.label)} ${left ? "left" : "used"}" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${pc}"><i style="width:${pc}%"></i></span>
      <span class="qp">${pc}%</span><span class="hint">${left ? "left · " : ""}${esc(resetText(l.resets_at))}</span></div>`;
  }).join("")}</div>`;
}
function renderSharing() {
  if (S.tab !== "profiles") return;
  if (!S.sharing) { $("#main").innerHTML = `<div class="empty">${LOADER}</div>`; return; }
  const src = S.profiles[0];
  $("#main").innerHTML = `
    <div class="toolbar"><span class="hint">A shared item is a link to the folder of <b>${esc(src.label)}</b>, the source profile: install or edit it once and every profile gets it.</span>
      <button class="btn" data-pimport style="margin-left:auto">Import profile…</button>
      <button class="btn" id="ptemplates">Templates…</button>
      <button class="btn primary" data-newprofile>New profile</button></div>
    ${accountsHtml()}
    <div class="section-title">Your profiles</div>
    <div class="table">${S.profiles.map(p => `<div class="prow"><div class="txt">
        <div class="t">${esc(p.label)} ${badge(p.id)} ${p.primary ? `<span class="badge b-none">source</span>` : ""}
          ${p.active ? `<span class="live" style="margin-left:0">session open</span>` : ""}${p.missing ? `<span class="badge b-warn">folder missing</span>` : ""}</div>
        ${p.missing ? `<div class="acct">Its folder <code>${esc(p.dir)}</code> does not exist any more: ${p.restore_from
          ? `restore it from the export of ${esc(p.restore_from.day)}, or delete the profile.` : "put it back, or delete the profile."}</div>` : `<div class="acct${p.email ? "" : " none"}">${p.email ? `Signed in as <b>${esc(p.email)}</b>` : "Not signed in"}${signInIssue(p.id)}</div>${p.github ? `<div class="acct">GitHub as <b>${esc(p.github)}</b></div>` : ""}`}
        <div class="m"><code>${esc(p.command)}</code> · <code>${esc(p.dir)}</code> · ${plural(p.conv, "conversation", "conversations")} · ${plural(p.projects, "project", "projects")} · ${plural(p.memories, "memory", "memories")}</div></div>
      <div class="acts">${p.missing ? (p.restore_from ? `<button class="btn small primary" data-prestore="${p.id}">Restore from export…</button>` : "") : `<button class="btn small" data-pext="${p.id}" data-ext="skills">Skills</button><button class="btn small" data-pext="${p.id}" data-ext="mcp">MCP</button><button class="btn small" data-pexport="${p.id}">Export…</button>`}<button class="btn small" data-pedit="${p.id}">Edit</button>
        ${p.primary ? "" : `<button class="btn small danger" data-pdel="${p.id}">Delete</button>`}</div></div>`).join("")}</div>
    ${remotesHtml()}
    <div class="section-title">Sharing</div>
    <div class="health">${S.sharing.map(p => `<div class="hcard"><h2>${esc(p.label)} <span class="hint" style="font-weight:400">shares from ${esc(p.source)}</span></h2>
      <div class="share"><div class="txt"><b>Everything</b><div>Skills, agents, commands, plugins, CLAUDE.md and every project, conversations included: only the account stays different</div></div>
        <button class="btn small primary" data-pall="${p.id}">Share everything…</button></div>
      ${p.items.map(it => `<div class="share">
        <div class="txt"><b>${esc(it.item)}</b><div>${esc(it.desc)}${it.shared ? "" : it.linked ? ` · shared with ${esc(it.linked)}` : it.own ? " · own copy" : " · not present"}
          ${it.only_own.length ? `<br><span class="issue">only here: ${it.only_own.slice(0, 6).map(esc).join(", ")}${it.only_own.length > 6 ? "…" : ""}</span>` : ""}</div></div>
        <label class="switch" title="${it.shared || it.linked ? "Shared" : "Separate"}"><input type="checkbox" data-share="${esc(it.item)}" data-prof="${p.id}" ${it.shared || it.linked ? "checked" : ""} aria-label="Share ${esc(it.item)}"><span></span></label>
      </div>`).join("")}</div>`).join("") || `<div class="empty">There is only one profile: create a second one to share.</div>`}</div>
    ${byFolderHtml()}
    ${githubHtml()}`;
  $("#ptemplates").onclick = manageTemplates;
  wireByFolder();
  wireGithub();
  wireRemotes();
  document.querySelectorAll("[data-pall]").forEach(b => b.onclick = () => shareEverything(b.dataset.pall));
  document.querySelectorAll("[data-share]").forEach(cb => cb.onchange = async () => {
    const p = S.sharing.find(x => x.id === cb.dataset.prof), it = p.items.find(x => x.item === cb.dataset.share);
    const on = cb.checked && !it.linked;  // a link to another profile: unticking separates it
    const sub = on
      ? `${esc(p.label)} will use <code>${esc(it.item)}</code> from ${esc(p.source)}.` + (it.own ? ` Its current copy goes to the backup${it.only_own.length ? `, including <b>${plural(it.only_own.length, "item", "items")} ${esc(p.source)} does not have</b>: ${it.only_own.slice(0, 8).map(esc).join(", ")}` : ""}.` : "")
      : `${esc(p.label)} gets its own copy of <code>${esc(it.item)}</code>: from then on, changes no longer flow between profiles.`;
    let plan = null;
    try { plan = await api(`/api/sharing/preview?profile=${encodeURIComponent(p.id)}&item=${encodeURIComponent(it.item)}&shared=${on ? 1 : 0}`); } catch {}
    if (!(await confirmBox(on ? "Share?" : "Separate?", sub + (plan ? planDetails(plan.items, esc(p.source)) : ""), on ? "Share" : "Separate"))) { cb.checked = !on; return; }
    try { await run(() => api("/api/sharing", { profile: p.id, item: it.item, shared: on })); } catch {}
    loadSharing();
  });
}
const SHARE_NEW = ["skills", "plugins", "agents", "commands", "CLAUDE.md", "settings.json"];

// Share everything: the profile keeps only its account. With another profile than the source (any
// one), and settings.json too when asked: then the GitHub account and commit identity are that profile's.
async function shareEverything(pid) {
  const others = S.profiles.filter(x => x.id !== pid);
  const gh = id => S.github?.profiles?.find(x => x.id === id)?.user || "";
  const sameGithub = to => !!gh(pid) && gh(pid) === gh(to);
  let to = others[0].id, settings = sameGithub(to), p;
  const plan = async () => api(`/api/sharing/everything/preview?${new URLSearchParams({ profile: pid, to, settings: settings ? "1" : "0" })}`);
  try { p = await plan(); } catch (e) { return toast(e.message, "", true); }
  const li = x => `<li>${x}</li>`;
  const says = p => {
    const items = p.items.filter(i => i.action === "share"), projects = p.projects.filter(r => r.action === "share");
    const done = p.items.filter(i => i.action === "already").length + p.projects.filter(r => r.action === "already").length;
    const skipped = p.projects.filter(r => r.action === "skip");
    const heldItems = p.items.filter(i => i.action === "skip" && i.reason);
    if (!items.length && !projects.length) return `<p>${esc(p.profile)} already shares everything it can with ${esc(p.target)}.</p>`;
    return `${items.length ? `<div class="section-title">Settings and extensions</div><ul>${items.map(i => li(`<b>${esc(i.item)}</b>${i.join.length ? ` · ${plural(i.join.length, "item", "items")} only ${esc(p.profile)} has ${i.join.length === 1 ? "moves" : "move"} to ${esc(p.target)}` : ""}${i.backup.length ? ` · <span class="issue">${i.backup.length === 1 && i.backup[0] === i.item ? "its own copy" : esc(i.backup.join(", ")) + ` (different in ${esc(p.target)})`} goes to the backup</span>` : ""}`)).join("")}</ul>` : ""}
      ${projects.length ? `<div class="section-title">Projects</div><ul>${projects.map(r => li(`<code>${esc(r.pretty)}</code>${r.joins ? ` · ${plural(r.joins, "conversation", "conversations")} of ${esc(p.profile)} join` : ""}${r.holder !== p.target ? ` · held by ${esc(r.holder)}` : ""}`)).join("")}</ul>` : ""}
      ${heldItems.length ? `<p class="hint">Not shared: ${heldItems.map(i => `<b>${esc(i.item)}</b> (${esc(i.reason)})`).join(", ")}.</p>` : ""}
      ${skipped.length ? `<p class="hint">Not shared: ${skipped.map(r => `<code>${esc(r.pretty)}</code> (${esc(r.reason)})`).join(", ")}.</p>` : ""}
      ${done ? `<p class="hint">${plural(done, "item is", "items are")} shared already.</p>` : ""}
      ${p.active ? `<div class="danger-box">A Claude Code session is open in ${esc(p.profile)} or ${esc(p.target)}: close it first, so it does not write into files while they move.</div>` : ""}`;
  };
  const ghNote = () => settings ? (sameGithub(to) ? `Both use the GitHub account <b>${esc(gh(to))}</b>: nothing changes there.` : `<span class="issue">${esc(label(pid))} will use the GitHub account and commit identity of ${esc(label(to))}${gh(to) ? ` (<b>${esc(gh(to))}</b>)` : ""}.</span>`)
    : `It keeps its own: permissions, hooks, enabled plugins, model and status line stay separate, with its GitHub account and commit identity.`;
  const resP = modal({ title: `Share everything: ${label(pid)}`, sub: `${esc(label(pid))} will use the same files as the profile you pick: what changes in one, the other sees too. Only the Claude account stays different.`,
    body: `<label class="field">With <select id="sea" aria-label="Profile to share everything with">${others.map(o => `<option value="${esc(o.id)}">${esc(o.label)}</option>`).join("")}</select></label>
      <label class="field"><input type="checkbox" id="ses" ${settings ? "checked" : ""}> Also <code>settings.json</code></label>
      <p class="hint" id="seg">${ghNote()}</p>
      <div id="seplan">${says(p)}</div>
      <p class="hint">Projects opened later in one profile only are not shared by themselves: use Share everything again. Do not use one conversation from two profiles at the same time. Everything goes to one backup, so one Restore undoes it.</p>`,
    actions: [{ label: "Share everything", kind: "primary", value: "ok" }] });
  const redraw = async () => {  // the dialog may be gone when the answer comes
    try { p = await plan(); } catch (e) { const el = $("#seplan"); if (el) el.innerHTML = `<div class="danger-box">${esc(e.message)}</div>`; return; }
    const el = $("#seplan"), g = $("#seg"); if (el) el.innerHTML = says(p); if (g) g.innerHTML = ghNote();
  };
  $("#sea").onchange = e => { to = e.target.value; settings = sameGithub(to); $("#ses").checked = settings; redraw(); };
  $("#ses").onchange = e => { settings = e.target.checked; redraw(); };
  const res = await resP;
  if (!res) return;
  try { await run(() => api("/api/sharing/everything", { profile: pid, to, settings })); } catch { return; }
  loadSharing();
}

// ---------- a GitHub account per profile ----------
// Every profile has its own GitHub CLI folder; the menu picks which signed-in account is active there.
// The table is a draft, as in Settings: changes are marked and saved together with Save changes.
S.ghDraft = {};
// The saved value of a field; a GIT_SSH_COMMAND written by hand is "=custom" in the SSH key menu.
const ghBase = (p, k) => k === "ssh" && p.ssh_custom ? "=custom" : (p[k] || "");
const ghVal = (p, k) => (S.ghDraft[p.id] && k in S.ghDraft[p.id]) ? S.ghDraft[p.id][k] : ghBase(p, k);
const ghChanged = p => ["user", "name", "email", "ssh"].some(k => ghVal(p, k) !== ghBase(p, k));
function githubHtml() {
  const g = S.github;
  if (!g) return "";
  const src = esc(S.profiles[0].label);
  const account = p => {
    if (p.shared) return `<span class="hint">the account of the profile its <code>settings.json</code> is shared with</span>`;
    if (!p.set_up) return `<button class="btn small" data-ghsetup="${p.id}">Give it its own folder</button>`;
    const cur = ghVal(p, "user");
    const users = [...new Set([...(p.user ? [p.user] : []), ...g.accounts])];
    return `<select data-ghacc="${p.id}" aria-label="GitHub account of ${esc(p.label)}">
      ${cur ? "" : `<option value="" selected disabled>not signed in</option>`}
      ${users.map(u => `<option value="${esc(u)}" ${u === cur ? "selected" : ""}>${esc(u)}</option>`).join("")}
      <option value="+">Another account…</option></select>${p.renamed && cur === p.user ? `
      <div class="hint ghrenamed"><span class="badge b-warn">renamed</span> Now <b>${esc(p.renamed)}</b> on GitHub: the name ${esc(p.user)} may be someone else's.
        <button class="btn small" data-ghrelogin="${p.id}">Sign in again…</button></div>` : ""}`;
  };
  const sshKey = p => {
    const cur = ghVal(p, "ssh"), keys = g.ssh_keys || [];
    const listed = keys.some(k => k.path === p.ssh);
    return `<select data-ghssh="${p.id}" aria-label="SSH key of ${esc(p.label)}">
      <option value="" ${cur === "" ? "selected" : ""}>default keys</option>
      ${p.ssh_custom ? `<option value="=custom" ${cur === "=custom" ? "selected" : ""}>own command</option>` : ""}
      ${p.ssh && !listed ? `<option value="${esc(p.ssh)}" ${cur === p.ssh ? "selected" : ""}>${esc(p.ssh)}</option>` : ""}
      ${keys.map(k => `<option value="${esc(k.path)}" ${k.path === cur ? "selected" : ""}>${esc(k.path.split("/").pop())}${k.comment ? ` (${esc(k.comment)})` : ""}</option>`).join("")}
      </select>${p.ssh_missing ? `<div class="hint" data-ghsshnote="${p.id}" ${cur === p.ssh ? "" : "hidden"}><span class="badge b-warn">missing</span> ${esc(p.ssh)} is not there any more: pick another key.</div>`
      : p.ssh_custom ? `<div class="hint" data-ghsshnote="${p.id}" ${cur === "=custom" ? "" : "hidden"}><code>${esc(p.ssh_custom)}</code></div>` : ""}`;
  };
  // two rows per profile: the fields, then the note on who the commits go out as, under the commit
  // fields and the SSH key together (the first three cells span both)
  const rows = g.profiles.map(p => `<tr data-ghrow="${p.id}" class="${ghChanged(p) ? "changed" : ""}"><td rowspan="2">${esc(p.label)}</td><td rowspan="2">${account(p)}</td>
      <td class="path" rowspan="2"><code>${esc(p.dir)}</code>${p.default ? ` <span class="hint">(also your terminal)</span>` : ""}</td>
      <td class="ghcommits"><div class="ghid"><input class="text" data-ghname="${p.id}" value="${esc(ghVal(p, "name"))}" placeholder="${esc(p.suggest?.name || "Name (required)")}" aria-label="Commit name in ${esc(p.label)}">
        <input class="text" data-ghemail="${p.id}" value="${esc(ghVal(p, "email"))}" placeholder="${esc(p.suggest?.email || "Email (required)")}" aria-label="Commit email in ${esc(p.label)}"></div>
        </td><td>${sshKey(p)}</td></tr>
      <tr data-ghsub="${p.id}" class="${ghChanged(p) ? "changed" : ""}"><td colspan="2">${ghIdentityHtml(p)}</td></tr>`).join("");
  return `<h2 class="section-title">GitHub</h2>
    <div class="ext-head" style="margin-top:0"><span class="hint">Each profile has its own GitHub CLI folder: <code>gh</code> and <code>git push</code> in its Claude Code sessions use the account picked here, and its commits carry the name and email written here. Left empty, they are filled in from its account: the name of its GitHub profile and its <code>…@users.noreply.github.com</code> address, which GitHub links to the account. Tokens stay in the system keychain. <b>SSH key</b> is the key in <code>${esc(g.ssh_dir)}</code> that <code>git</code> uses for <code>git@…</code> remotes (<code>GIT_SSH_COMMAND</code>); a key with a passphrase must be in the SSH agent, since Claude Code cannot type it.</span></div>
    ${g.gh ? "" : `<div class="notice"><div class="txt"><b>The GitHub CLI is not installed</b><span>Install it with <code>brew install gh</code>, then sign in with <code>gh auth login</code>.</span></div></div>`}
    ${g.git_uses_gh === false ? `<div class="notice"><div class="txt"><b>git push ignores the profile's account</b><span>git does not ask <code>gh</code> for GitHub passwords. Run <code>gh auth setup-git</code> once in a terminal.</span></div>
      <button class="btn small" data-copy="gh auth setup-git">Copy command</button></div>` : ""}
    <div class="table ghtable"><table><thead><tr><th>Profile</th><th>GitHub account</th><th>Folder</th><th>Commits by</th><th>SSH key</th></tr></thead><tbody>${rows}</tbody></table></div>
    <div class="savebar" id="gh-bar" hidden><span id="gh-count"></span><span class="grow"></span><button class="btn" id="gh-cancel">Cancel</button><button class="btn primary" id="gh-save">Save changes</button></div>
    ${githubAccountsHtml()}`;
}
// Who the commits of a profile go out as now (the saved values), and whether that is its account:
// an identity changed by mistake shows up here instead of in the history of every project.
function ghIdentityHtml(p) {
  if (!p.name || !p.email) return "";
  const who = `<b>${esc(p.name)}</b> &lt;${esc(p.email)}&gt;`;
  const owner = (/^(?:\d+\+)?([^@+]+)@users\.noreply\.github\.com$/i.exec(p.email) || [])[1];
  if (!p.user || !p.suggest || p.email.toLowerCase() === p.suggest.email.toLowerCase())
    return `<div class="ghnow ok" title="Commits go out as ${esc(p.name)} <${esc(p.email)}>">Commits go out as ${who}${p.user && p.suggest ? ` <span class="okmark">✓ ${esc(p.user)}</span>` : ""}</div>`;
  const whose = owner ? `the address of <b>${esc(owner)}</b>, not of ${esc(p.user)}` : `not the address of ${esc(p.user)}, its account`;
  return `<div class="ghnow warn"><span class="badge b-warn">not ${esc(p.user)}</span> Commits go out as ${who}: ${whose}.
    <button class="btn small" data-ghuse="${p.id}">Use ${esc(p.user)}'s</button></div>`;
}
function ghMark() {
  const g = S.github; if (!g) return;
  const changed = g.profiles.filter(ghChanged);
  document.querySelectorAll("[data-ghrow], [data-ghsub]").forEach(r => r.classList.toggle("changed", changed.some(p => p.id === (r.dataset.ghrow || r.dataset.ghsub))));
  const bar = $("#gh-bar"); if (!bar) return;
  bar.hidden = !changed.length;
  $("#gh-count").textContent = plural(changed.length, "profile changed", "profiles changed");
}
window.addEventListener("beforeunload", e => { if (S.github?.profiles.some(ghChanged)) { e.preventDefault(); e.returnValue = ""; } });
async function copyCommand(text, btn) {
  try { await navigator.clipboard.writeText(text); btn.textContent = "Copied"; setTimeout(() => { btn.textContent = "Copy command"; }, 1500); }
  catch { toast("Copy it by hand: " + text, "", true); }
}
async function githubPost(path, body) {
  try { await run(() => api(path, body)); } catch {}
  await refresh(); loadSharing();
}
// The accounts signed in on this computer, whichever folder they are in
function githubAccountsHtml() {
  const g = S.github, list = g.account_list || [];
  const rows = list.map(a => `<tr><td><b>${esc(a.user)}</b></td>
      <td>${a.used_by.length ? a.used_by.map(esc).join(", ") : `<span class="hint">no profile</span>`}</td>
      <td class="path">${a.folders.map(f => `<code>${esc(f)}</code>`).join(" · ")}</td>
      <td class="acts">${a.insecure ? `<span class="badge b-warn" title="Its token is written in hosts.yml, not in the keychain: other profiles cannot use it">token in hosts.yml</span>`
        : a.used_by.length ? `<button class="btn small" disabled title="In use: connect another account to ${esc(a.used_by.join(", "))} first">Remove…</button>`
        : `<button class="btn small danger" data-ghremove="${esc(a.user)}">Remove…</button>`}</td></tr>`).join("");
  return `<div class="ext-head"><h2>Accounts</h2><span class="hint">Every GitHub account signed in on this computer. A new one is added in <code>${esc(g.accounts_dir)}</code>, so no profile changes: connect it to a profile above.</span>
      <button class="btn" id="gh-addacc">Add account…</button></div>
    <div class="table ghtable">${rows ? `<table><thead><tr><th>Account</th><th>Used by</th><th>Folders</th><th><span class="vh">Actions</span></th></tr></thead><tbody>${rows}</tbody></table>`
      : `<div class="empty">No GitHub account is signed in yet: add one.</div>`}</div>`;
}
function signInAnother(p) {
  return signInModal(`Another GitHub account for ${p.label}`,
    `Sign in once in a terminal: the account becomes the active one in <code>${esc(p.dir)}</code>, and every other profile can pick it from its menu too.${p.default ? " Your terminal uses it as well." : ""}`,
    (p.default ? "" : `GH_CONFIG_DIR=${p.dir} `) + "gh auth login");
}
async function signInModal(title, sub, cmd) {
  const resP = modal({ title, sub,
    body: `<div class="form"><div class="cmdrow"><pre class="log" id="gh-cmd">${esc(cmd)}</pre><button class="btn small" id="gh-copy">Copy command</button></div>
      <div class="hint">The token goes to the system keychain; cc-profiles only reads the user's name.</div></div>`,
    actions: [{ label: "I signed in, refresh", kind: "primary", value: "ok" }], cancel: "Close" });
  $("#gh-copy").onclick = e => copyCommand(cmd, e.target);
  await resP;
  await refresh(); loadSharing();
}
function wireGithub() {
  const g = S.github;
  if (!g) return;
  const prof = id => g.profiles.find(x => x.id === id);
  document.querySelectorAll("[data-copy]").forEach(b => b.onclick = () => copyCommand(b.dataset.copy, b));
  document.querySelectorAll("[data-ghsetup]").forEach(b => b.onclick = () => githubPost("/api/github/setup", { profile: b.dataset.ghsetup }));
  document.querySelectorAll("[data-ghrelogin]").forEach(b => b.onclick = () => {
    const p = S.github.profiles.find(x => x.id === b.dataset.ghrelogin);
    signInModal(`Sign in again to GitHub for ${p.label}`,
      `The account was renamed to <b>${esc(p.renamed)}</b> after signing in. Sign in once more with it, then pick it in the menu.`,
      (p.default ? "" : `GH_CONFIG_DIR=${p.dir} `) + "gh auth login");
  });
  $("#gh-addacc")?.addEventListener("click", () => signInModal("Add a GitHub account",
    `Sign in once in a terminal, in <code>${esc(g.accounts_dir)}</code>: no profile changes account. Then connect it to the profiles you want.`,
    `GH_CONFIG_DIR=${g.accounts_dir} gh auth login`));
  document.querySelectorAll("[data-ghremove]").forEach(b => b.onclick = async () => {
    const a = g.account_list.find(x => x.user === b.dataset.ghremove);
    const logout = `gh auth logout --hostname github.com --user ${a.user}`;
    if (!(await confirmBox(`Remove ${a.user}?`, `It is taken off ${a.folders.map(f => `<code>${esc(f)}</code>`).join(", ")}; those files go to the backup first. Its token stays in the system keychain: to delete it too, run <code>${esc(logout)}</code> afterwards.`, "Remove", "danger"))) return;
    githubPost("/api/github/remove", { user: a.user });
  });
  const draft = (id, k, v) => { (S.ghDraft[id] = S.ghDraft[id] || {})[k] = v; ghMark(); };
  document.querySelectorAll("[data-ghacc]").forEach(sel => sel.onchange = () => {
    const p = prof(sel.dataset.ghacc);
    if (sel.value === "+") { sel.value = ghVal(p, "user"); return signInAnother(p); }
    draft(p.id, "user", sel.value);
  });
  document.querySelectorAll("[data-ghuse]").forEach(b => b.onclick = () => {  // into the fields: Save changes writes it
    const p = prof(b.dataset.ghuse);
    $(`[data-ghname="${p.id}"]`).value = p.suggest.name; $(`[data-ghemail="${p.id}"]`).value = p.suggest.email;
    draft(p.id, "name", p.suggest.name); draft(p.id, "email", p.suggest.email);
  });
  document.querySelectorAll("[data-ghssh]").forEach(sel => sel.onchange = () => {
    const p = prof(sel.dataset.ghssh), note = $(`[data-ghsshnote="${p.id}"]`);
    draft(p.id, "ssh", sel.value);
    if (note) note.hidden = sel.value !== ghBase(p, "ssh");  // the note is about the saved key
  });
  document.querySelectorAll("[data-ghname]").forEach(i => i.oninput = () => draft(i.dataset.ghname, "name", i.value.trim()));
  document.querySelectorAll("[data-ghemail]").forEach(i => i.oninput = () => draft(i.dataset.ghemail, "email", i.value.trim()));
  document.querySelectorAll("[data-ghname], [data-ghemail]").forEach(i => i.onkeydown = e => { if (e.key === "Enter" && !$("#gh-bar").hidden) $("#gh-save").click(); });
  $("#gh-cancel").onclick = () => { S.ghDraft = {}; const y = window.scrollY; renderSharing(); window.scrollTo(0, y); };
  $("#gh-save").onclick = async () => {
    const changes = g.profiles.filter(ghChanged).map(p => {
      const c = { profile: p.id };
      if (ghVal(p, "user") !== (p.user || "")) c.user = ghVal(p, "user");
      if (ghVal(p, "name") !== (p.name || "") || ghVal(p, "email") !== (p.email || "")) { c.name = ghVal(p, "name"); c.email = ghVal(p, "email"); }
      if (ghVal(p, "ssh") !== ghBase(p, "ssh")) c.ssh = ghVal(p, "ssh");
      return c;
    });
    try { await run(() => api("/api/github/save", { changes })); } catch { return; }
    S.ghDraft = {};
    await refresh(); loadSharing();
  };
  ghMark();
}

// ---------- profile by folder ----------
function byFolderHtml() {
  const x = S.shell;
  if (!x) return "";
  const on = x.installed.length > 0, files = l => l.map(f => `<code>${esc(f)}</code>`).join(", ");
  const rules = x.rules.map(r => `<li><code>${esc(r.text)}</code> <span class="hint">${r.exact ? "this folder only" : "any path containing it"}</span>
      <span aria-hidden="true">→</span> ${r.profile === "shared" ? `<span class="badge b-shared">All profiles</span> <span class="hint">default profile</span>` : badge(r.profile)}</li>`).join("");
  const state = on ? `On: the line is in ${files(x.installed)}.`
    : x.targets.length ? `Off. Turning it on adds one line to ${files(x.targets.map(t => t.file))}.`
    : `Off. Your shell (${esc(x.shell || "unknown")}) is not zsh or bash: add the output of <code>cc-profiles shell-init bash</code> to its startup file by hand.`;
  return `<h2 class="section-title">Profile by folder</h2>
    <div class="sec"><div class="b">
      <div class="hint">The rules below link folders to profiles; the Projects tab uses the same ones. When this is on, typing <code>claude</code> in a terminal starts Claude Code in the profile of the folder you are in, and folders without a rule keep the default profile.</div>
      <div class="share bf-switch">
        <div class="txt"><span class="bf-t">Pick the profile from the folder when I run claude</span><div>${state}${x.on_path ? "" : ` <span class="issue">cc-profiles was not found in <code>PATH</code>: the line needs it in your terminal.</span>`}</div></div>
        <label class="switch" title="${on ? "On" : "Off"}"><input type="checkbox" id="bf-switch" ${on ? "checked" : ""} aria-label="Pick the profile from the folder when I run claude"><span></span></label>
      </div>
      <div class="share"><div class="txt"><span class="bf-t">Rules: folder → profile</span>
        ${rules ? `<ul class="bf-rules">${rules}</ul>` : `<div>No rules yet: add one from the Projects tab with Assign….</div>`}</div></div>
      <div class="share"><div class="txt"><span class="bf-t">Try a folder</span>
        <div class="bf-try">${folderField("bf-path", "", "~/code/work/api", "Folder to try", 'list="bf-list"')}
          <datalist id="bf-list">${x.projects.map(p => `<option value="${esc(p.path)}">`).join("")}</datalist>
          <button class="btn" id="bf-go">Try</button></div>
        <div id="bf-result" role="status"></div></div></div>
    </div></div>`;
}
function wireByFolder() {
  const sw = $("#bf-switch");
  if (!sw) return;
  sw.onchange = async () => {
    const x = S.shell, on = sw.checked;
    const sub = on
      ? `Adds one line at the end of ${plural(x.targets.length, "file", "files")}.` + x.targets.map(t => `<div style="margin-top:8px">To <code>${esc(t.file)}</code>:</div><pre class="log" style="margin-top:4px">${esc(t.line)}</pre>`).join("")
        + `<div style="margin-top:8px">The file is backed up first. Open a new terminal afterwards. A <code>CLAUDE_CONFIG_DIR</code> you set yourself still wins.</div>`
      : `Removes the line ending in <code># cc-profiles: profile by folder</code> from ${x.installed.map(f => `<code>${esc(f)}</code>`).join(", ")}, and nothing else. In new terminals <code>claude</code> then always starts in the default profile.`;
    if (!(await confirmBox(on ? "Pick the profile from the folder?" : "Stop picking the profile from the folder?", sub, on ? "Turn on" : "Turn off"))) { sw.checked = !on; return; }
    try { await run(() => api("/api/shell", { install: on })); } catch {}
    loadSharing();
  };
  const go = async () => {
    const out = $("#bf-result"), path = $("#bf-path").value.trim();
    if (!/^[\/~]/.test(path)) { out.innerHTML = `<span class="issue err">Type an absolute folder, or one starting with ~</span>`; return; }
    try {
      const w = await api("/api/shell/which?path=" + encodeURIComponent(path));
      const where = `<code>${esc(w.path)}</code>${w.exists ? "" : " (not on disk yet)"}`;
      out.innerHTML = w.profile
        ? `${where}: ${badge(w.profile)} ` + (w.default ? `the default profile, <code>CLAUDE_CONFIG_DIR</code> left unset.` : `<code>CLAUDE_CONFIG_DIR=${esc(w.dir)}</code>`)
        : `${where}: ` + (w.rule === "shared" ? `a rule says all profiles, so claude starts in the default profile.` : `no rule matches, so claude starts in the default profile.`);
    } catch (e) { out.innerHTML = `<span class="issue err">${esc(e.message)}</span>`; }
  };
  $("#bf-go").onclick = go;
  $("#bf-path").onkeydown = e => { if (e.key === "Enter") go(); };
}
// mode "remote": the same dialog, set to a remote machine (Profiles → Remote machines → Add)
async function newProfile(mode = "local") {
  let tpl = [], gh = null, rm = S.remotes;
  try { tpl = (await api("/api/templates")).templates; } catch {}
  try { gh = await api("/api/github"); } catch {}
  try { rm = await api("/api/remotes"); } catch {}
  const LOCAL_SUB = "Creates the folder <code>~/.claude-&lt;id&gt;</code> and a <code>claude-&lt;id&gt;</code> command in <code>~/.local/bin</code> that starts Claude Code in it.";
  const opts = S.profiles.map(p => `<label><input type="radio" name="base" value="${p.id}" ${p.id === S.profiles[0].id ? "checked" : ""}> Copy of ${esc(p.label)} <span class="hint">(settings, MCP servers; you log in again)</span></label>`).join("")
    + tpl.map(t => `<label><input type="radio" name="base" value="template:${esc(t.name)}"> From template: ${esc(t.name)} <span class="hint">(${esc(t.items.join(", ") || "empty")})</span></label>`).join("");
  const resP = modal({ title: "New profile", sub: `<span id="np-sub">${LOCAL_SUB}</span>`,
    body: `<div class="seg" id="np-where" role="group" aria-label="Where Claude Code runs" style="margin-bottom:14px">
        <button data-npwhere="local" aria-pressed="true" class="on">On this computer</button>
        <button data-npwhere="remote" aria-pressed="false" ${rm ? "" : "disabled"}>On another computer (SSH)</button></div>
      <div class="form" id="np-remote" hidden>${rm ? remoteFieldsHtml(rm) : ""}</div>
      <div class="form" id="np-local">
      <label class="f">Name<input class="text" id="np-label" placeholder="e.g. Work"></label>
      <label class="f">Id (folder and command)<input class="text" id="np-id" placeholder="e.g. work"></label>
      <div class="hint" id="np-cmd"></div>
      <div class="radio">${opts}<label><input type="radio" name="base" value=""> Empty</label></div>
      <label class="check" id="np-projwrap"><input type="checkbox" id="np-proj"> also copy project conversations, history and memories</label>
      <div id="np-share"><div class="hint">Share with ${esc(S.profiles[0].label)}:</div>
      <div class="checks">${SHARE_NEW.map(i => `<label><input type="checkbox" name="share" value="${i}" ${i === "skills" || i === "plugins" ? "checked" : ""}> <code>${i}</code></label>`).join("")}</div></div>
      <div class="hint" id="np-tpl" hidden></div>
      ${gh?.gh ? `<div class="hint">It gets its own GitHub CLI folder, <code id="np-ghdir">~/.config/gh-&lt;id&gt;</code>, signed in as your current account until you pick another one in Profiles → GitHub.</div>` : ""}
    </div>`, actions: [{ label: "Create profile", kind: "primary", value: "ok" }] });
  // On this computer, or on another one: the same dialog shows the fields of one or the other
  let where = "local";
  const setWhere = w => {
    where = w;
    document.querySelectorAll("[data-npwhere]").forEach(b => { b.classList.toggle("on", b.dataset.npwhere === w); b.setAttribute("aria-pressed", String(b.dataset.npwhere === w)); });
    $("#np-local").hidden = w !== "local"; $("#np-remote").hidden = w !== "remote";
    $("#np-sub").innerHTML = w === "local" ? LOCAL_SUB : remoteSub(rm);
    $('.modal .foot [data-i="0"]').textContent = w === "local" ? "Create profile" : "Add remote machine";
  };
  document.querySelectorAll("[data-npwhere]").forEach(b => b.onclick = () => { setWhere(b.dataset.npwhere); $(w2field(where)).focus(); });
  const w2field = w => w === "local" ? "#np-label" : "#r-label";
  if (rm) wireRemoteFields();
  if (mode === "remote" && rm) setWhere("remote");
  $(w2field(where)).focus();  // modal() focused the first field, a hidden one when on this computer
  const L = $("#np-label"), I = $("#np-id"); let touched = false;
  const slug = v => v.toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 30);
  const upd = () => {
    $("#np-cmd").innerHTML = I.value ? `Command <code>claude-${esc(I.value)}</code> · folder <code>~/.claude-${esc(I.value)}</code>` : "";
    if ($("#np-ghdir")) $("#np-ghdir").textContent = `~/.config/gh-${I.value || "<id>"}`;
  };
  L.oninput = () => { if (!touched) I.value = slug(L.value); upd(); };
  I.oninput = () => { touched = true; upd(); };
  // A template fills the items it holds; an item shared with the source is linked instead,
  // and the hint says which of the template's copies that skips. Plugins are never in a template.
  const src = esc(S.profiles[0].label);
  let shareTouched = false;
  const shareBoxes = () => [...document.querySelectorAll('input[name="share"]')];
  const tplHint = () => {
    const base = document.querySelector('input[name="base"]:checked')?.value || "";
    const t = base.startsWith("template:") && tpl.find(x => x.name === base.slice(9));
    $("#np-tpl").hidden = !t;
    if (!t) return;
    const nouns = { skills: ["skill", "skills"], agents: ["agent", "agents"], commands: ["command", "commands"] };
    const lines = shareBoxes().filter(c => c.checked).map(c => {
      const i = c.value, n = (t.counts || {})[i] || 0;
      if (i === "plugins") return `<code>plugins</code>: shared with ${src}`;
      if (!n) return `<code>${esc(i)}</code>: shared with ${src} (the template has none)`;
      return `<code>${esc(i)}</code>: shared with ${src}, the template's ${nouns[i] ? `${plural(n, ...nouns[i])} ${n === 1 ? "is" : "are"}` : `<code>${esc(i)}</code> is`} not copied`;
    });
    $("#np-tpl").innerHTML = `The profile gets the template's own copies of what is not shared: settings, <code>CLAUDE.md</code>, permissions, skills, agents, commands, output styles and MCP servers.
      Plugins are never in a template: share <code>plugins</code> to give the new profile the plugins of ${src}.`
      + (lines.length ? `<ul class="np-list">${lines.map(l => `<li>${l}</li>`).join("")}</ul>` : "");
  };
  shareBoxes().forEach(c => c.addEventListener("change", () => { shareTouched = true; tplHint(); }));
  document.querySelectorAll('input[name="base"]').forEach(r => r.onchange = () => {
    const isTpl = r.value.startsWith("template:");
    $("#np-projwrap").style.display = r.value && !isTpl ? "" : "none";
    // until the choices are changed by hand: a template keeps its own skills, plugins come from the source
    if (!shareTouched) shareBoxes().forEach(c => { c.checked = c.value === "plugins" || (!isTpl && c.value === "skills"); });
    tplHint();
  });
  const res = await resP;
  if (!res) return;
  if (where === "remote") return submitRemote(res.el);
  const v = sel => $(sel, res.el);
  const base = v('input[name="base"]:checked').value;
  const body = { label: v("#np-label").value, id: v("#np-id").value,
    base, include_projects: v("#np-proj").checked,
    share: [...res.el.querySelectorAll('input[name="share"]:checked')].map(c => c.value) };
  const req = base.startsWith("template:")
    ? () => api("/api/templates/create", { name: base.slice(9), label: body.label, id: body.id, share: body.share })
    : () => api("/api/profiles/create", body);
  try { await run(req); } catch { return; }
  await refresh(); if (S.tab === "profiles") loadSharing();
}
async function manageTemplates() {
  let data;
  try { data = await api("/api/templates"); } catch (e) { toast(e.message, "", true); return; }
  const list = () => data.templates.length ? `<div class="table">${data.templates.map(t => `<div class="prow"><div class="txt">
      <div class="t">${esc(t.name)}</div>
      <div class="m">from ${esc(t.from)} · ${esc(t.created.replace("T", " ").slice(0, 16))} · ${esc(t.items.join(", ") || "empty")} · ${plural(t.skills, "skill", "skills")} · ${plural(t.mcp, "MCP server", "MCP servers")} · ${size(t.size)}</div></div>
      <div class="acts"><button class="btn small danger" data-tdel="${esc(t.name)}">Delete</button></div></div>`).join("")}</div>`
    : `<div class="hint">No templates yet.</div>`;
  const resP = modal({ title: "Profile templates",
    sub: `A template holds settings, <code>CLAUDE.md</code>, permissions, skills, agents, commands, output styles and MCP servers: never conversations, memories or login credentials. Templates live in <code>${esc(data.dir)}</code>; pick one in New profile.`,
    body: `<div id="tp-list">${list()}</div>
      <div class="form" style="margin-top:12px">
        <label class="f">Profile to save as a template<select id="tp-prof">${S.profiles.map(p => `<option value="${p.id}">${esc(p.label)}</option>`).join("")}</select></label>
        <label class="f">Template name<input class="text" id="tp-name" placeholder="e.g. Client base" autocomplete="off"></label></div>`,
    actions: [{ label: "Save template", kind: "primary", value: "save" }] });
  const box = $("#tp-list");
  box.onclick = async e => {
    const name = e.target.closest("[data-tdel]")?.dataset.tdel;
    if (!name || !(await confirmBox(`Delete the template ${name}?`, "The file goes to the backup: Restore brings it back.", "Delete", "danger"))) return;
    try { await run(() => api("/api/templates/delete", { name })); data = await api("/api/templates"); } catch { return; }
    box.innerHTML = list();
  };
  const res = await resP;
  if (!res) return;
  try { await run(() => api("/api/templates/save", { profile: $("#tp-prof", res.el).value, name: $("#tp-name", res.el).value.trim() })); } catch {}
}
async function editProfile(id) {
  const p = S.profiles.find(x => x.id === id);
  const base = p.dir.split("/").pop(), parent = p.dir.slice(0, p.dir.length - base.length);
  const folder = base.startsWith(".claude-") ? base.slice(8) : base;
  const resP = modal({ title: `Edit ${p.label}`, sub: `<code>${esc(p.dir)}</code>`,
    body: `<div class="form">
      <label class="f">Name (UI and status line)<input class="text" id="pe-label" value="${esc(p.label)}"></label>
      <label class="f">Command${p.primary ? " (this is Claude Code itself and cannot change)" : " (launcher in ~/.local/bin)"}
        <input class="text" id="pe-cmd" value="${esc(p.command)}" ${p.primary ? "disabled" : ""}></label>
      <label class="f">Folder${p.primary ? " (where Claude Code looks by default: it cannot change)" : ` (${esc(parent)}.claude-…)`}
        <input class="text" id="pe-dir" value="${esc(folder)}" ${p.primary ? "disabled" : ""} autocomplete="off" spellcheck="false"></label>
      <div class="hint" id="pe-dirplan" aria-live="polite"></div></div>`,
    actions: [{ label: "Save", kind: "primary", value: "ok" }] });
  const inp = $("#pe-dir"), box = $("#pe-dirplan");
  let asked = 0;
  const plan = async () => {
    const name = inp.value.trim(), n = ++asked;
    if (p.primary || !name || name === folder) { box.innerHTML = ""; return; }
    let r;
    try { r = await api(`/api/profiles/rename-folder/preview?${new URLSearchParams({ id, name })}`); }
    catch (e) { if (n === asked && box.isConnected) box.innerHTML = `<span class="issue">${esc(e.message)}</span>`; return; }
    if (n !== asked || !box.isConnected) return;
    box.innerHTML = `<code>${esc(r.from)}</code> becomes <code>${esc(r.to)}</code>`
      + (r.files.length ? `; the paths in ${r.files.map(f => `<code>${esc(f)}</code>`).join(", ")} follow` : "")
      + (r.link_count ? `; ${plural(r.link_count, "link", "links")} of ${esc(r.links.join(", "))} into it ${r.link_count === 1 ? "follows" : "follow"}` : "")
      + `. <span class="issue">Then log in again with /login in ${esc(r.command || r.profile)}: the login is kept under the folder's old name.</span>`;
  };
  if (!p.primary) inp.oninput = plan;
  const res = await resP;
  if (!res) return;
  const label = $("#pe-label", res.el).value, command = $("#pe-cmd", res.el).value, name = p.primary ? "" : $("#pe-dir", res.el).value.trim();
  try {
    if (label.trim() !== p.label || (!p.primary && command.trim() !== p.command)) await run(() => api("/api/profiles/update", { id, label, command }));
    if (name && name !== folder) await run(() => api("/api/profiles/rename-folder", { id, name }));
  } catch {}
  await refresh(); loadSharing();
}
async function deleteProfile(id) {
  const p = S.profiles.find(x => x.id === id);
  const others = S.profiles.filter(x => x.id !== id);
  const keep = others.length > 0 && p.conv + p.memories > 0;  // with something to lose, moving it is the default
  const resP = modal({ title: `Delete ${p.label}?`,
    sub: `<code>${esc(p.dir)}</code> · ${plural(p.conv, "conversation", "conversations")} · ${plural(p.projects, "project", "projects")} · ${plural(p.memories, "memory", "memories")}`,
    body: `<div class="form">
      ${p.active ? `<div class="danger-box">A session is open in ${esc(p.label)}: a running Claude Code would keep writing to a folder that is gone. Close it first.
        <label class="check" style="margin-top:8px"><input type="checkbox" id="pd-force"> Delete it anyway</label></div>` : ""}
      <div class="radio" role="radiogroup" aria-label="What happens to its conversations and memories">
        <label><input type="radio" name="pd" value="" ${keep ? "" : "checked"}> Delete everything</label>
        ${others.length ? `<label><input type="radio" name="pd" value="merge" ${keep ? "checked" : ""}> Move its conversations, memories and history to
          <select id="pd-into" aria-label="Profile to move them to">${others.map(o => `<option value="${esc(o.id)}">${esc(o.label)}</option>`).join("")}</select></label>` : ""}
      </div>
      <div class="hint" id="pd-plan" aria-live="polite"></div>
      <div class="hint">The profile and its <code>${esc(p.command)}</code> command are removed too. Everything can be undone from the Backups tab.</div>
      <label class="f"><span>Type “<b>${esc(p.label)}</b>” to confirm</span><input class="text" id="pd-confirm" autocomplete="off"></label>
    </div>`,
    actions: [{ label: "Delete profile", kind: "danger", value: "ok" }] });
  const btn = document.querySelector('.modal [data-i="0"]'), inp = $("#pd-confirm"), box = $("#pd-plan");
  const force = $("#pd-force"), sel = $("#pd-into");
  const into = () => document.querySelector('input[name="pd"]:checked')?.value === "merge" ? sel.value : "";
  const ready = () => { btn.disabled = inp.value.trim() !== p.label || (force && !force.checked); };
  inp.oninput = ready;
  if (force) force.onchange = ready;
  ready();
  let asked = 0;
  const showPlan = async () => {
    const to_id = into(), n = ++asked;
    box.innerHTML = `<span class="spinner"></span>`;
    let plan;
    try { plan = await api(`/api/profiles/delete/preview?id=${encodeURIComponent(id)}${to_id ? "&merge_into=" + encodeURIComponent(to_id) : ""}`); }
    catch (e) { if (n === asked) box.textContent = e.message; return; }
    if (n !== asked || !box.isConnected) return;
    const to = esc(plan.into || "");
    box.innerHTML = (plan.into
      ? `Moves to ${to}: ${plural(plan.projects, "project", "projects")}, ${plural(plan.conversations, "conversation", "conversations")}, ${plural(plan.memories, "memory", "memories")}, ${plural(plan.prompts, "prompt", "prompts")}${plan.settings ? `, the settings of ${plural(plan.settings, "project", "projects")}` : ""}. Then the folder goes to the backup.`
      : `Nothing is moved: the whole folder <code>${esc(plan.folder)}</code> goes to the backup.`) + planDetails(plan.items, to);
  };
  document.querySelectorAll('input[name="pd"]').forEach(r => r.onchange = showPlan);
  if (sel) sel.onchange = () => { document.querySelector('input[name="pd"][value="merge"]').checked = true; showPlan(); };
  showPlan();
  const res = await resP;
  if (!res) return;
  const merge_into = res.el.querySelector('input[name="pd"]:checked').value === "merge" ? $("#pd-into", res.el).value : "";
  try { await run(() => api("/api/profiles/delete", { id, merge_into, force: !!$("#pd-force", res.el)?.checked })); } catch { return; }
  if (S.mem.profile === id) { S.mem.profile = null; S.mem.project = null; }
  await refresh(); loadSharing();
}

// A profile whose folder is gone, back from its latest export (the automatic export, or one saved there)
async function restoreFromExport(id) {
  const p = S.profiles.find(x => x.id === id);
  if (!p?.restore_from) return;
  const ok = await modal({ title: `Restore ${p.label}`,
    sub: `Puts <code>${esc(p.dir)}</code> back from the export of ${esc(p.restore_from.day)}: settings, memories and conversations as they were then. The login is never in an export: log in again with /login. Undo removes the folder again.`,
    body: `<div class="hint">From <code>${esc(p.restore_from.file)}</code></div>`,
    actions: [{ label: "Restore", kind: "primary", value: true }] });
  if (!ok) return;
  try { await run(() => api("/api/profiles/restore-export", { id })); } catch {}
  await refresh(); loadSharing();
}
