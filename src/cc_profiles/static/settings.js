// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Andrea Iannarone
// Settings, status line, hooks, keyboard shortcuts, theme.

// ---------- settings ----------
// Reloading the same profile keeps the page where it is: no spinner, same scroll.
async function loadSettings(pid) {
  const same = S.set?.profile === pid && S.set.data, y = window.scrollY;
  if (!same) { S.set = { profile: pid, data: null, rawFile: S.set?.rawFile || "settings", draft: {} }; renderSettings(); }
  try {
    const [data, sl, hooks, keys] = await Promise.all([api("/api/settings?profile=" + pid), api("/api/statusline?profile=" + pid),
      api("/api/hooks?profile=" + pid), api("/api/keybindings?profile=" + pid)]);
    Object.assign(S.set, { data, sl, hooks, keys, draft: same ? S.set.draft || {} : {} });
    slDraft();
  } catch (e) { toast(e.message, "", true); }
  renderSettings();
  if (same) window.scrollTo(0, y);
}
window.addEventListener("beforeunload", e => { if (S.set?.data && genChanged().length) { e.preventDefault(); e.returnValue = ""; } });
// General: changes wait in a draft (key → the value to send) until Save changes.
// reqOf turns a stored value into that form, so an edit undone by hand is no change.
function reqOf(f, v) {
  if (f.off_value !== undefined) return v === f.off_value ? false : v == null ? true : v;
  if (f.type === "bool" && v == null && f.default !== undefined) return f.default;
  if (f.type === "list" && Array.isArray(v)) return listValue(v.filter(x => typeof x === "string"), v);
  return v ?? null;
}
// A list's entries as edited, one per line, then the objects it also holds, which the page keeps
function listValue(lines, old) {
  const all = [...lines.map(x => x.trim()).filter(Boolean), ...(Array.isArray(old) ? old.filter(x => typeof x !== "string") : [])];
  return all.length ? all : null;
}
function storedOf(f, r) {  // the reverse, to draw a draft value
  if (f.off_value !== undefined) return r === false ? f.off_value : r === true ? null : r;
  return r;
}
const genChanged = () => Object.keys(S.set.draft).filter(k => { const f = S.set.data.fields.find(x => x.key === k); return f && JSON.stringify(S.set.draft[k]) !== JSON.stringify(reqOf(f, f.value)); });
function genMark() {
  const keys = genChanged();
  document.querySelectorAll("[data-srow]").forEach(r => r.classList.toggle("changed", keys.includes(r.dataset.srow)));
  const bar = $("#gen-bar"); if (!bar) return;
  bar.hidden = !keys.length;
  $("#gen-count").textContent = plural(keys.length, "unsaved change", "unsaved changes");
}
function genRedraw() {  // after a reset or a copy: redraw in place
  const y = window.scrollY; renderSettings(); window.scrollTo(0, y);
}

// ---------- status line ----------
// The draft holds what the form shows until it is saved; switching mode re-renders only this section.
function slDraft() {
  const sl = S.set.sl, v = sl.value || {};
  const ids = sl.parts_available.map(p => p.id), saved = sl.parts.map(x => x.split(":"));
  const parts = saved.map(([id]) => id).filter(id => ids.includes(id));
  const brackets = Object.fromEntries(sl.parts_available.map(p => [p.id, p.brackets]));
  saved.forEach(([id, br]) => { if (br) brackets[id] = br; });
  S.set.slDraft = { mode: sl.mode, parts, order: [...parts, ...ids.filter(i => !parts.includes(i))], brackets,
                    separator: sl.separator, colors: sl.colors, limits: sl.limits || "used", command: sl.mode === "custom" ? v.command || "" : "",
                    padding: v.padding ?? "", refreshInterval: v.refreshInterval ?? "", hide: v.hideVimModeIndicator === true };
  S.set.slSaved = slKey(S.set.slDraft);
}
// What decides whether there is something to save: the order of unticked parts does not count.
const slKey = dr => JSON.stringify(dr.mode === "off" ? { mode: "off" } : {
  mode: dr.mode, parts: dr.mode === "builtin" ? slParts(dr) : null,
  separator: dr.mode === "builtin" ? dr.separator : null, colors: dr.mode === "builtin" ? dr.colors : null,
  limits: dr.mode === "builtin" ? dr.limits : null,
  command: dr.mode === "custom" ? dr.command.trim() : null, padding: String(dr.padding ?? ""), refresh: String(dr.refreshInterval ?? ""), hide: dr.hide });
// The ticked parts in line order, each with its brackets: "model:square".
const slParts = dr => dr.order.filter(i => dr.parts.includes(i)).map(i => `${i}:${dr.brackets[i]}`);
// SGR escapes (bold, dim, the 8 colors and grey) to spans; everything else is text.
function ansiHtml(text) {
  let out = "", open = 0;
  for (const piece of text.split(/(\x1b\[[0-9;]*m)/)) {
    const m = piece.match(/^\x1b\[([0-9;]*)m$/);
    if (!m) { out += esc(piece); continue; }
    const codes = m[1].split(";").filter(Boolean);
    if (!codes.length || codes.includes("0")) { out += "</span>".repeat(open); open = 0; continue; }
    const cls = codes.map(c => c === "1" ? "b" : c === "2" ? "d" : /^(3[1-7]|90)$/.test(c) ? "a" + c : "").filter(Boolean).join(" ");
    out += `<span class="${cls}">`; open++;
  }
  return out + "</span>".repeat(open);
}
// A preset fills the draft (nothing is saved): it is "on" while the draft is exactly that preset.
const slPresetOn = (dr, p) => slParts(dr).join(",") === p.parts.join(",") && dr.separator === p.separator && dr.colors === p.colors && dr.limits === p.limits;
function slApplyPreset(p) {
  const dr = S.set.slDraft, ids = p.parts.map(x => x.split(":")[0]);
  dr.parts = ids;
  dr.order = [...ids, ...dr.order.filter(i => !ids.includes(i))];
  S.set.sl.parts_available.forEach(x => { dr.brackets[x.id] = p.brackets || x.brackets; });
  p.parts.forEach(x => { const [id, br] = x.split(":"); dr.brackets[id] = br; });
  Object.assign(dr, { separator: p.separator, colors: p.colors, limits: p.limits });
}
const slBr = (sl, br, text) => { const b = sl.brackets.find(x => x.id === br); return b ? b.left + text + b.right : text; };
function statusLineSection() {
  const st = S.set, sl = st.sl, dr = st.slDraft;
  if (!sl) return "";
  const where = sl.value ? `Now: ${sl.mode === "builtin" ? "made by cc-profiles" : "your command"}, in ${srcBadge(sl.source)}` : "Now: off";
  const byId = Object.fromEntries(sl.parts_available.map(p => [p.id, p]));
  const dirty = slKey(dr) !== st.slSaved;
  return `<section class="sec" id="sl-sec"><div class="h"><h2>Status line</h2><span class="hint">The line Claude Code shows under the prompt. ${where}</span></div>
    <div class="b">
      <div class="seg" style="max-width:460px" role="group" aria-label="Status line">${[["off", "Off"], ["builtin", "Made by cc-profiles"], ["custom", "Your command"]].map(([m, l]) =>
        `<button data-slmode="${m}" class="${dr.mode === m ? "on" : ""}" aria-pressed="${dr.mode === m}">${l}</button>`).join("")}</div>
      ${dr.mode === "builtin" ? `
        ${sl.presets?.length ? `<div class="slpresets" role="group" aria-label="Presets"><span class="hint">Presets</span>${sl.presets.map(p => { const on = slPresetOn(dr, p); return `<button class="chip ${on ? "on" : ""}" data-slpreset="${p.id}" aria-pressed="${on}" title="${esc(p.description)}">${esc(p.label)}</button>`; }).join("")}</div>` : ""}
        <div class="slgrid">
          <ul class="slparts" aria-label="What to show, in order: drag or use the arrows">${dr.order.map((id, i) => { const p = byId[id], on = dr.parts.includes(id); return `
            <li class="${on ? "" : "off"}" draggable="true" data-slitem="${id}">
              <span class="grip" aria-hidden="true">⋮⋮</span>
              <label><input type="checkbox" data-slpart="${id}" ${on ? "checked" : ""}> ${esc(p.label)}</label>
              <select class="slbr" data-slbr="${id}" aria-label="Brackets around ${esc(p.label)}">${sl.brackets.map(b => `<option value="${b.id}" ${dr.brackets[id] === b.id ? "selected" : ""}>${b.id === "none" ? "no brackets" : esc(b.left + "…" + b.right)}</option>`).join("")}</select>
              <span class="smp">${esc(slBr(sl, dr.brackets[id], dr.limits === "left" && p.sample_left || p.sample))}</span>
              <span class="mv"><button class="btn small" data-slmove="${id}" data-dir="-1" ${i === 0 ? "disabled" : ""} aria-label="Move ${esc(p.label)} up">↑</button><button class="btn small" data-slmove="${id}" data-dir="1" ${i === dr.order.length - 1 ? "disabled" : ""} aria-label="Move ${esc(p.label)} down">↓</button></span>
            </li>`; }).join("")}</ul>
          <div class="slside">
            <div class="f">Separator<div class="seg slsep" role="group" aria-label="Separator">${sl.separators.map(x => `<button data-slsep="${x.id}" class="${dr.separator === x.id ? "on" : ""}" aria-pressed="${dr.separator === x.id}" aria-label="${x.id === "space" ? "two spaces" : x.id}" title="${x.id === "space" ? "Two spaces" : esc(x.text.trim())}">${esc(x.text.trim() || "␣")}</button>`).join("")}</div></div>
            <div class="f">Brackets: each piece has its own, in its row; or all the same<div class="seg slsep" role="group" aria-label="Brackets for every piece">${sl.brackets.map(b => `<button data-slbrall="${b.id}" aria-label="${b.id === "none" ? "no brackets anywhere" : b.id + " brackets everywhere"}" title="${b.id === "none" ? "No brackets anywhere" : "Use " + esc(b.left + " " + b.right) + " everywhere"}">${b.id === "none" ? "–" : esc(b.left + b.right)}</button>`).join("")}<button data-slbrall="default" title="Back to each piece's own brackets" aria-label="each piece's own brackets">mix</button></div></div>
            <div class="f">Rate limits: used, or left with the time to the reset when half or less is left<div class="seg" style="max-width:240px" role="group" aria-label="Rate limits">${[["used", "Used"], ["left", "Left"]].map(([v, l]) => `<button data-sllim="${v}" class="${dr.limits === v ? "on" : ""}" aria-pressed="${dr.limits === v}">${l}</button>`).join("")}</div></div>
            <label class="c"><input type="checkbox" id="sl-colors" ${dr.colors ? "checked" : ""}> Colors <span class="hint">(your terminal's own; context and limits turn yellow at 70% used, red at 90%)</span></label>
          </div>
        </div>
        <div class="slpreview" id="sl-preview" aria-live="polite" aria-label="Preview with sample data"></div>
        <div class="hint" style="margin-top:6px">Preview with sample data; the branch shows inside a git repository. Saved as <code>${esc(sl.script)}</code>, a shell script that reads Claude Code's data with <code>jq</code>.
          ${sl.jq ? "" : ` <b>jq is not installed</b>: until you install it (<code>brew install jq</code>), the line shows only the profile.`}</div>
        <details class="slscript"><summary>Show the script</summary><pre class="code" id="sl-script"></pre></details>
        ${sl.script_is_other ? `<div class="danger-box" style="margin-top:10px"><code>${esc(sl.script)}</code> was not made by cc-profiles and is never overwritten: rename it to use this, or pick <b>Your command</b> to run it.</div>` : ""}` : ""}
      ${dr.mode === "custom" ? `<div class="slopts" style="margin-top:14px"><label class="f" style="flex:1;min-width:240px">Command<input class="text" style="width:100%" id="sl-cmd" value="${esc(dr.command)}" placeholder="e.g. sh ~/.claude/my-statusline.sh" autocomplete="off" spellcheck="false"></label></div>
        <div class="hint" style="margin-top:6px">Claude Code runs it with the session's data as JSON on stdin and shows what it prints. cc-profiles never runs it.</div>` : ""}
      ${dr.mode !== "off" ? `<div class="slopts">
        <label class="f">Padding<input class="text" type="number" min="0" step="1" id="sl-pad" value="${esc(dr.padding)}" placeholder="0"></label>
        <label class="f">Refresh every (s)<input class="text" type="number" min="1" step="1" id="sl-ref" value="${esc(dr.refreshInterval)}" placeholder="on events"></label>
        <label class="c"><input type="checkbox" id="sl-hide" ${dr.hide ? "checked" : ""}> Hide the vim mode indicator</label></div>` : ""}
      <div class="row-end"><span class="grow hint" id="sl-dirty">${dirty ? "Unsaved changes" : ""}</span><button class="btn" id="sl-all" title="Give every other profile the status line saved in this one">Apply to all…</button><button class="btn primary" id="sl-save" ${dirty ? "" : "disabled"}>Save status line</button></div>
    </div></section>`;
}
function slRead() {
  const dr = S.set.slDraft, num = id => { const v = $(id)?.value; return v === undefined ? undefined : v === "" ? "" : parseInt(v, 10); };
  if (dr.mode === "builtin") { dr.parts = [...document.querySelectorAll("[data-slpart]")].filter(c => c.checked).map(c => c.dataset.slpart); dr.colors = $("#sl-colors").checked; }
  if (dr.mode === "custom") dr.command = $("#sl-cmd").value;
  if (dr.mode !== "off") { dr.padding = num("#sl-pad"); dr.refreshInterval = num("#sl-ref"); dr.hide = $("#sl-hide").checked; }
}
function slDirty() {
  const dirty = slKey(S.set.slDraft) !== S.set.slSaved;
  $("#sl-dirty").textContent = dirty ? "Unsaved changes" : "";
  $("#sl-save").disabled = !dirty;
  document.querySelectorAll("[data-slpreset]").forEach(b => {  // the colors switch changes the draft without a re-render
    const on = slPresetOn(S.set.slDraft, S.set.sl.presets.find(p => p.id === b.dataset.slpreset));
    b.classList.toggle("on", on); b.setAttribute("aria-pressed", String(on));
  });
}
let slSeq = 0;
async function slPreview() {
  const box = $("#sl-preview"); if (!box) return;
  const dr = S.set.slDraft, parts = slParts(dr), seq = ++slSeq;
  try {
    const r = await api(`/api/statusline/preview?profile=${S.set.profile}&parts=${encodeURIComponent(parts.join(","))}&separator=${dr.separator}&colors=${dr.colors ? 1 : 0}&limits=${dr.limits}`);
    if (seq !== slSeq || !$("#sl-preview")) return;  // a newer preview is on its way
    $("#sl-preview").innerHTML = parts.length ? ansiHtml(r.text) : `<span class="d">Tick something to show</span>`;
    $("#sl-script").textContent = r.script;
  } catch {}
}
function renderStatusLine(focus) {
  const sec = $("#sl-sec"); if (!sec) return;
  sec.outerHTML = statusLineSection();
  bindStatusLine();
  if (focus) $(focus)?.focus();
}
function bindStatusLine() {
  const st = S.set, pid = st.profile, dr = st.slDraft;
  if (!$("#sl-sec")) return;
  const changed = () => { slRead(); slDirty(); slPreview(); };
  const move = (id, to) => { const o = dr.order.filter(x => x !== id); o.splice(Math.max(0, Math.min(to, o.length)), 0, id); dr.order = o; };
  document.querySelectorAll("[data-slmode]").forEach(b => b.onclick = () => { slRead(); dr.mode = b.dataset.slmode; renderStatusLine(); });
  // a ticked part joins the end of the line, an unticked one leaves it: the list reads in line order
  document.querySelectorAll("[data-slpart]").forEach(c => c.onchange = () => {
    slRead(); const id = c.dataset.slpart, shown = dr.order.filter(x => x !== id && dr.parts.includes(x));
    move(id, shown.length); renderStatusLine(`[data-slpart="${id}"]`);
  });
  document.querySelectorAll("[data-slbr]").forEach(sel => sel.onchange = () => { slRead(); dr.brackets[sel.dataset.slbr] = sel.value; renderStatusLine(`[data-slbr="${sel.dataset.slbr}"]`); });
  document.querySelectorAll("[data-slbrall]").forEach(b => b.onclick = () => {
    slRead(); const v = b.dataset.slbrall;
    st.sl.parts_available.forEach(p => { dr.brackets[p.id] = v === "default" ? p.brackets : v; });
    renderStatusLine(`[data-slbrall="${v}"]`);
  });
  document.querySelectorAll("[data-slpreset]").forEach(b => b.onclick = () => {
    slRead(); slApplyPreset(st.sl.presets.find(p => p.id === b.dataset.slpreset)); renderStatusLine(`[data-slpreset="${b.dataset.slpreset}"]`);
  });
  document.querySelectorAll("[data-slsep]").forEach(b => b.onclick = () => { slRead(); dr.separator = b.dataset.slsep; renderStatusLine(`[data-slsep="${dr.separator}"]`); });
  document.querySelectorAll("[data-sllim]").forEach(b => b.onclick = () => { slRead(); dr.limits = b.dataset.sllim; renderStatusLine(`[data-sllim="${dr.limits}"]`); });
  document.querySelectorAll("[data-slmove]").forEach(b => b.onclick = () => {
    slRead(); const id = b.dataset.slmove, d = +b.dataset.dir;
    move(id, dr.order.indexOf(id) + d);
    const next = `[data-slmove="${id}"][data-dir="${d}"]`;
    renderStatusLine($(next) && !document.querySelector(next)?.disabled ? next : `[data-slpart="${id}"]`);
  });
  let dragged = null;
  document.querySelectorAll("[data-slitem]").forEach(li => {
    li.ondragstart = e => { dragged = li.dataset.slitem; li.classList.add("drag"); e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", dragged); };
    li.ondragend = () => { li.classList.remove("drag"); document.querySelectorAll(".slparts li.over").forEach(x => x.classList.remove("over")); };
    li.ondragover = e => { if (!dragged) return; e.preventDefault(); li.classList.add("over"); };
    li.ondragleave = () => li.classList.remove("over");
    li.ondrop = e => {
      e.preventDefault(); if (!dragged || dragged === li.dataset.slitem) return;
      slRead(); move(dragged, dr.order.filter(x => x !== dragged).indexOf(li.dataset.slitem)); dragged = null; renderStatusLine();
    };
  });
  ["#sl-colors", "#sl-hide"].forEach(id => { if ($(id)) $(id).onchange = changed; });
  ["#sl-cmd", "#sl-pad", "#sl-ref"].forEach(id => { if ($(id)) $(id).oninput = () => { slRead(); slDirty(); }; });
  slDirty();
  slPreview();
  $("#sl-save").onclick = async () => {
    slRead();
    const opt = v => v === "" || Number.isNaN(v) ? null : v;
    const body = { profile: pid, mode: dr.mode, parts: slParts(dr), separator: dr.separator, colors: dr.colors, limits: dr.limits,
                   command: dr.command, padding: opt(dr.padding), refreshInterval: opt(dr.refreshInterval), hideVimModeIndicator: dr.hide };
    try { await run(() => api("/api/statusline", body)); } catch { return; }
    st.sl = await api("/api/statusline?profile=" + pid); slDraft(); renderStatusLine();
  };
  $("#sl-all").onclick = async () => {
    if (slKey(dr) !== st.slSaved && !(await confirmBox("Unsaved changes", "<b>Apply to all</b> uses the status line saved in this profile, without the changes you have not saved yet. Go on?", "Go on"))) return;
    if (await applyAll("Use this status line in every profile?", `/api/statusline/all/preview?profile=${pid}`,
        `The status line saved in <b>${esc(label(pid))}</b> goes to every other profile. One made by cc-profiles gets its own script in each profile, and shows each profile's name.`,
        "Apply to all", () => api("/api/statusline/all", { profile: pid }))) { st.sl = await api("/api/statusline?profile=" + pid); slDraft(); renderStatusLine(); }
  };
}
const listItem = x => typeof x === "string" ? x : x?.path ?? JSON.stringify(x);
const fmt = v => Array.isArray(v) ? v.map(listItem).join(", ") : v === null || v === undefined ? "default" : v === "" ? "none" : typeof v === "boolean" ? (v ? "on" : "off") : String(v);
const srcBadge = src => src === "local" ? `<span class="badge b-warn src" title="settings.local.json wins over settings.json">settings.local.json</span>`
  : src === "settings" ? `<span class="badge b-none src">settings.json</span>`
  : src === "global" ? `<span class="badge b-none src" title="The profile's global config. Claude Code moved some of these settings to settings.json: a change is saved there">.claude.json</span>` : `<span class="badge b-default src">default</span>`;
function selectOptions(f) {
  const opt = o => `<option value="${esc(o.value)}" ${o.value === f.value ? "selected" : ""}>${esc(o.label)}</option>`;
  const groups = [...new Set(f.options.map(o => o.group))];
  if (groups.length < 2) return f.options.map(opt).join("");
  return groups.map(g => g ? `<optgroup label="${esc(g)}">${f.options.filter(o => o.group === g).map(opt).join("")}</optgroup>`
                           : f.options.filter(o => !o.group).map(opt).join("")).join("");
}
const optionDesc = (f, v) => v == null || v === "" ? f.default_desc || "" : f.options?.find(o => o.value === v)?.desc || "";
function fieldInput(f) {
  if (f.type === "select") return `<select data-sfield="${f.key}" style="flex:1;min-width:0" aria-label="${esc(f.label)}">
      <option value="" ${f.value == null ? "selected" : ""}>— default${f.default != null && f.options?.find(o => o.value === f.default) ? ": " + esc(f.options.find(o => o.value === f.default).label) : ""} —</option>
      ${selectOptions(f)}</select>`;
  if (f.off_value !== undefined) return `<label class="switch"><input type="checkbox" data-sfield="${f.key}" ${f.value !== f.off_value ? "checked" : ""} aria-label="${esc(f.label)}"><span></span></label>${typeof f.value === "string" && f.value !== f.off_value ? `<span class="hint" title="${esc(f.value)}">custom text, kept</span>` : ""}`;
  if (f.type === "bool" && f.value != null && typeof f.value !== "boolean") return `<span class="hint">custom value: edit it in the advanced editor</span>`;
  if (f.type === "bool") return `<label class="switch"><input type="checkbox" data-sfield="${f.key}" ${f.value === true || (f.value == null && f.default === true) ? "checked" : ""} aria-label="${esc(f.label)}"><span></span></label>`;
  if (f.type === "list") {
    if (f.value != null && !Array.isArray(f.value)) return `<span class="hint">custom value: edit it in the advanced editor</span>`;
    const v = f.value || [], lines = v.filter(x => typeof x === "string"), kept = v.length - lines.length;
    return `<textarea class="text slist" data-sfield="${f.key}" rows="${Math.min(8, Math.max(2, lines.length + 1))}" spellcheck="false" placeholder="${esc(f.placeholder ? "e.g. " + f.placeholder : "")}" aria-label="${esc(f.label)}, one per line">${esc(lines.join("\n"))}</textarea>
      ${kept ? `<span class="hint">+ ${plural(kept, "entry", "entries")} with options, kept: edit ${kept === 1 ? "it" : "them"} in the advanced editor</span>` : ""}`;
  }
  const list = f.suggest?.length ? `list="dl-${f.key}"` : "";
  return `<input class="text" ${f.type === "number" ? 'type="number" min="1" step="1"' : ""} data-sfield="${f.key}" value="${esc(f.value ?? "")}" placeholder="default" ${list} aria-label="${esc(f.label)}">
    ${f.suggest?.length ? `<datalist id="dl-${f.key}">${f.suggest.map(v => `<option value="${esc(v)}">`).join("")}</datalist>` : ""}
`;
}
function renderSettings() {
  if (S.tab !== "settings") return;
  const st = S.set, d = st?.data;
  const seg = `<div class="seg" style="max-width:360px">${S.profiles.map(p => `<button data-setprof="${p.id}" class="${st?.profile === p.id ? "on" : ""}">${esc(p.label)}</button>`).join("")}</div>`;
  if (!d) { $("#main").innerHTML = `<div class="toolbar">${seg}</div><div class="empty">${LOADER}</div>`; return; }
  const sh = f => f.shared ? `<span class="shared-note">shared with ${esc(S.profiles[0].label)}</span>` : "";
  const errs = ["settings", "local"].filter(k => d.files[k].error).map(k => `<div class="danger-box"><code>${esc(d.files[k].path)}</code>: ${esc(d.files[k].error)}. Fix it in the advanced editor below.</div>`).join("");
  $("#main").innerHTML = `<div class="toolbar">${seg}<span class="hint">Changes apply from the next Claude Code session in this profile. Every save goes to the backup.</span></div>
  <div class="setgrid">${errs}
    <section class="sec"><div class="h"><h2>General</h2><span class="hint">The settings of <code>/config</code> in Claude Code: the value in use and the file it comes from; the other profiles on the right. Options checked against Claude Code ${esc(d.schema_version)}.</span>${sh(d.files.settings)}</div>
      ${d.fields.map((f, i) => { const shownF = f.key in st.draft ? { ...f, value: storedOf(f, st.draft[f.key]) } : f; return `${f.group && f.group !== d.fields[i - 1]?.group ? `<h3 class="sgroup">${esc(f.group)}</h3>` : ""}<div class="srow" data-srow="${f.key}">
        <div class="l"><b>${esc(f.label)}${f.deprecated ? ` <span class="badge b-warn">deprecated</span>` : ""}</b><span>${esc(f.help)}</span></div>
        <div class="v">${fieldInput(shownF)} ${srcBadge(f.source)}
          ${f.source ? `<button class="btn small" data-sreset="${f.key}" title="Remove the setting and go back to the default" aria-label="Reset ${esc(f.label)}">×</button>` : ""}
          ${f.default_desc || f.options?.some(o => o.desc) ? `<div class="sdesc" data-sdesc="${f.key}">${esc(optionDesc(f, shownF.value))}</div>` : ""}</div>
        <div class="o">${f.others.map(o => `<div>${esc(o.label)}: <code>${esc(f.off_value !== undefined ? (o.value === f.off_value ? "off" : o.value == null ? "on" : "custom") : Array.isArray(o.value) ? plural(o.value.length, "entry", "entries") : f.options?.find(x => x.value === o.value)?.label || fmt(o.value))}</code>
          ${f.deprecated ? "" : JSON.stringify(o.value) !== JSON.stringify(f.value) ? `<button class="btn small" data-scopy="${f.key}" data-from="${o.id}">copy</button>` : `<span class="okmark">same</span>`}</div>`).join("") || "—"}
          ${!f.deprecated && f.others.some(o => JSON.stringify(o.value) !== JSON.stringify(f.value)) ? `<div><button class="btn small" data-sall="${f.key}" title="Give every other profile the value saved in this one">Apply to all…</button></div>` : ""}</div>
      </div>`; }).join("")}
      <div class="savebar" id="gen-bar" hidden><span id="gen-count"></span><span class="grow"></span><button class="btn" id="gen-cancel">Cancel</button><button class="btn primary" id="gen-save">Save changes</button></div>
    </section>

    ${statusLineSection()}

    <section class="sec"><div class="h"><h2>Global instructions · CLAUDE.md</h2><span class="hint"><code>${esc(d.claude_md.path)}</code> · loaded at the start of every session in this profile${d.claude_md.exists ? "" : " · does not exist yet: saving creates it"}</span>${sh(d.claude_md)}</div>
      <div class="b"><textarea class="code" id="cmd-text" spellcheck="false" aria-label="CLAUDE.md" placeholder="# Context&#10;&#10;In this profile you work on …">${esc(d.claude_md.content)}</textarea>
        <div class="row-end"><span class="grow">${plural(d.claude_md.content ? d.claude_md.content.split("\n").length : 0, "line", "lines")}</span><button class="btn primary" id="cmd-save">Save CLAUDE.md</button></div></div>
    </section>

    <section class="sec"><div class="h"><h2>Permissions</h2><span class="hint">One rule per line, in <code>settings.json</code>. E.g. <code>Bash(npm run test:*)</code>, <code>Read(~/Documents/**)</code>, <code>mcp__claude_ai_Gmail</code></span></div>
      <div class="b"><div class="perm">${[["allow", "Allow without asking"], ["ask", "Always ask"], ["deny", "Block"]].map(([k, l]) => `<label class="f">${l} <code>${k}</code>
          <textarea class="text" id="perm-${k}" spellcheck="false">${esc((d.permissions[k] || []).join("\n"))}</textarea>
          ${(d.permissions_local[k] || []).length ? `<span class="hint">+ ${d.permissions_local[k].length} in settings.local.json (edit them in the advanced editor)</span>` : ""}</label>`).join("")}</div>
        <div class="row-end"><span class="grow">deny wins over ask, which wins over allow.</span><button class="btn" id="perm-all">Add a rule to every profile…</button><button class="btn primary" id="perm-save">Save permissions</button></div></div>
    </section>

    ${hooksSection()}

    ${keysSection()}

    <section class="sec"><div class="h"><h2>Advanced editor</h2><span class="hint">Hooks, environment variables (<code>env</code>) and everything else. The JSON is checked before saving.</span></div>
      <div class="b"><div class="seg" style="max-width:420px;margin-bottom:10px">${["settings", "local"].map(k => `<button data-rawfile="${k}" class="${st.rawFile === k ? "on" : ""}">${k === "settings" ? "settings.json" : "settings.local.json"}</button>`).join("")}</div>
        <textarea class="code" id="raw-text" spellcheck="false" style="min-height:340px" aria-label="Raw JSON">${esc(d.files[st.rawFile].raw)}</textarea>
        <div class="row-end"><span class="grow" id="raw-status" aria-live="polite"></span>${sh(d.files[st.rawFile])}<button class="btn" id="raw-format">Format</button><button class="btn primary" id="raw-save">Save ${st.rawFile === "settings" ? "settings.json" : "settings.local.json"}</button></div></div>
    </section>

    <section class="sec"><div class="h"><h2>Global</h2><span class="hint"><code>${esc(d.global.path)}</code> · almost everything in here is Claude Code's internal state: shown, not edited.</span></div>
      <div class="b"><div class="srow" style="padding:0 0 10px;border:0"><div class="l"><b>Auto-updates</b><span>autoUpdates</span></div>
        <div class="v"><label class="switch"><input type="checkbox" id="g-auto" ${d.global.autoUpdates ? "checked" : ""} aria-label="Auto-updates"><span></span></label></div><div></div></div>
        <dl class="kv">${Object.entries(d.global.info).map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("")}</dl></div>
    </section>
  </div>`;
  bindSettings();
}
function bindSettings() {
  const st = S.set, d = st.data, pid = st.profile;
  bindStatusLine();
  bindHooks();
  bindKeys();
  const set = (f, r) => { st.draft[f.key] = r; genMark(); };
  document.querySelectorAll("[data-sfield]").forEach(el => {
    const f = d.fields.find(x => x.key === el.dataset.sfield);
    if (!f) return;
    if (f.off_value !== undefined) {  // on keeps a custom text the profile already has
      el.onchange = () => set(f, el.checked ? (typeof f.value === "string" && f.value !== f.off_value ? f.value : true) : false);
      return;
    }
    if (f.type === "bool") { el.onchange = () => set(f, el.checked); return; }
    if (f.type === "select") {
      el.onchange = () => {
        const dsc = document.querySelector(`[data-sdesc="${f.key}"]`);
        if (dsc) dsc.textContent = optionDesc(f, el.value);
        set(f, el.value === "" ? null : el.value);
      };
      return;
    }
    if (f.type === "list") { el.oninput = () => set(f, listValue(el.value.split("\n"), f.value)); return; }
    el.oninput = () => set(f, f.type === "number" ? (el.value === "" ? null : parseInt(el.value, 10)) : (el.value.trim() || null));
    el.onkeydown = e => { if (e.key === "Enter" && genChanged().length) $("#gen-save").click(); };
  });
  document.querySelectorAll("[data-sreset]").forEach(b => b.onclick = () => {
    const f = d.fields.find(x => x.key === b.dataset.sreset);
    st.draft[f.key] = null; genRedraw();
  });
  document.querySelectorAll("[data-scopy]").forEach(b => b.onclick = () => {
    const f = d.fields.find(x => x.key === b.dataset.scopy), o = f.others.find(x => x.id === b.dataset.from);
    st.draft[f.key] = reqOf(f, o.value); genRedraw();
  });
  $("#gen-cancel").onclick = () => { st.draft = {}; genRedraw(); };
  $("#gen-save").onclick = async () => {
    const values = Object.fromEntries(genChanged().map(k => [k, st.draft[k]]));
    try { await run(() => api("/api/settings/fields", { profile: pid, values })); } catch { return; }
    st.draft = {}; loadSettings(pid);
  };
  genMark();
  document.querySelectorAll("[data-sall]").forEach(b => b.onclick = async () => {
    const f = d.fields.find(x => x.key === b.dataset.sall);
    if (genChanged().includes(f.key) && !(await confirmBox("Unsaved change", `<b>Apply to all</b> uses the value of <b>${esc(f.label)}</b> saved in this profile, not the one you have not saved yet. Go on?`, "Go on"))) return;
    const shown = f.value === null || f.value === undefined ? "the default" : Array.isArray(f.value) ? plural(f.value.length, "entry", "entries") : f.options?.find(o => o.value === f.value)?.label || fmt(f.value);
    if (await applyAll(`Apply ${f.label.toLowerCase()} to every profile?`,
        `/api/settings/field/all/preview?profile=${encodeURIComponent(pid)}&key=${encodeURIComponent(f.key)}`,
        `<b>${esc(f.label)}</b>: <code>${esc(shown)}</code>, the value saved in ${esc(label(pid))}, goes to every other profile.`,
        "Apply to all", () => api("/api/settings/field/all", { profile: pid, key: f.key }))) loadSettings(pid);
  });
  $("#perm-all").onclick = async () => {
    const res = await modal({ title: "Add a rule to every profile", sub: "The rule is added to <code>settings.json</code> of each profile that does not have it yet. The next step shows which profiles change.",
      body: `<div class="form"><label class="f">List<select id="pa-list">${[["allow", "Allow without asking"], ["ask", "Always ask"], ["deny", "Block"]].map(([k, l]) => `<option value="${k}" ${k === "deny" ? "selected" : ""}>${l} (${k})</option>`).join("")}</select></label>
        <label class="f">Rule<input class="text" id="pa-rule" placeholder="e.g. Bash(rm -rf:*)" autocomplete="off"></label></div>`,
      actions: [{ label: "Preview", kind: "primary", value: "ok" }] });
    if (!res) return;
    const list = $("#pa-list", res.el).value, rule = $("#pa-rule", res.el).value.trim();
    if (!rule) { toast("Write a rule first, e.g. Bash(rm -rf:*)", "", true); return; }
    if (await applyAll(`Add the rule to every profile?`,
        `/api/settings/permissions/all/preview?list=${encodeURIComponent(list)}&rule=${encodeURIComponent(rule)}`,
        `<code>${esc(rule)}</code> is added to <code>${esc(list)}</code>.`,
        "Add to all", () => api("/api/settings/permissions/all", { list, rule }))) loadSettings(pid);
  };
  document.querySelectorAll("[data-setprof]").forEach(b => b.onclick = async () => {
    if (b.dataset.setprof === pid) return;
    if (genChanged().length && !(await confirmBox("Discard the changes?", `${plural(genChanged().length, "change", "changes")} to ${esc(label(pid))} ${genChanged().length === 1 ? "is" : "are"} not saved yet.`, "Discard"))) return;
    loadSettings(b.dataset.setprof);
  });
  document.querySelectorAll("[data-rawfile]").forEach(b => b.onclick = () => { st.rawFile = b.dataset.rawfile; renderSettings(); });
  $("#cmd-save").onclick = async () => { try { await run(() => api("/api/settings/claude-md", { profile: pid, content: $("#cmd-text").value })); } catch {} loadSettings(pid); };
  $("#perm-save").onclick = async () => {
    const rules = Object.fromEntries(["allow", "ask", "deny"].map(k => [k, $("#perm-" + k).value.split("\n")]));
    try { await run(() => api("/api/settings/permissions", { profile: pid, rules })); } catch {} loadSettings(pid);
  };
  const raw = $("#raw-text"), status = $("#raw-status");
  const check = () => { try { const v = JSON.parse(raw.value); if (typeof v !== "object" || Array.isArray(v) || v === null) throw new Error("must be an object { … }"); status.textContent = "Valid JSON"; status.style.color = "var(--ok)"; return true; }
    catch (e) { status.textContent = e.message; status.style.color = "var(--err)"; return false; } };
  raw.oninput = check; check();
  $("#raw-format").onclick = () => { if (check()) { raw.value = JSON.stringify(JSON.parse(raw.value), null, 2) + "\n"; } };
  $("#raw-save").onclick = async () => { if (!check()) return; try { await run(() => api("/api/settings/raw", { profile: pid, file: st.rawFile, content: raw.value })); } catch {} loadSettings(pid); };
  $("#g-auto").onchange = async e => { try { await run(() => api("/api/settings/global", { profile: pid, key: "autoUpdates", value: e.target.checked })); } catch {} loadSettings(pid); };
}

// ---------- hooks ----------
// The hooks of settings.json and settings.local.json, a row each. A hook is sent back with where
// it was and its fingerprint, so a file changed since the page loaded it is never edited blindly.
const hookAt = h => ({ file: h.file, event: h.event, group: h.group, index: h.index, fp: h.fp });
const hookQuery = h => Object.entries(hookAt(h)).map(([k, v]) => `${k}=${encodeURIComponent(v)}`).join("&");
function hookRow(h, i) {
  const ro = !!h.plugin;
  return `<tr><td><code>${esc(h.event)}</code></td><td>${h.matcher ? `<code>${esc(h.matcher)}</code>` : `<span class="hint">every</span>`}</td>
    <td class="hkrun"><code title="${esc(h.text)}">${esc(h.text)}</code>${h.type !== "command" ? ` <span class="badge b-none">${esc(h.type)}</span>` : ""}${h.timeout ? ` <span class="hint">${esc(h.timeout)} s</span>` : ""}${h.async ? ` <span class="badge b-none" title="Runs in the background, without blocking">async</span>` : ""}</td>
    <td>${ro ? `<span class="badge b-shared">${esc(h.plugin)}</span>` : srcBadge(h.file)}</td>
    <td class="r">${ro ? "" : `${h.type === "command" ? `<button class="btn small" data-hkedit="${i}">Edit</button>` : ""}<button class="btn small" data-hkcopy="${i}">Copy to…</button><button class="btn small" data-hkall="${i}">Copy to all…</button><button class="btn small danger" data-hkdel="${i}" aria-label="Delete the ${esc(h.event)} hook">Delete</button>`}</td></tr>`;
}
function hooksSection() {
  const h = S.set.hooks;
  if (!h) return "";
  const errs = Object.entries(h.files).filter(([, f]) => f.error).map(([, f]) => `<code>${esc(f.path)}</code>: ${esc(f.error)}`);
  return `<section class="sec" id="hk-sec"><div class="h"><h2>Hooks</h2><span class="hint">Commands Claude Code runs on its own events, e.g. a formatter after every edit. Events checked against Claude Code ${esc(h.schema_version)}; cc-profiles never runs them.</span></div>
    <div class="b">
      ${h.disabled ? `<div class="danger-box" style="margin-bottom:10px">All hooks are off in ${esc(h.disabled_in)} (<b>Turn off all hooks</b>, in General): none of these runs.</div>` : ""}
      ${errs.length ? `<div class="danger-box" style="margin-bottom:10px">${errs.join("<br>")}: fix it in the advanced editor.</div>` : ""}
      ${h.hooks.length || h.plugins.length ? `<div class="table"><table><thead><tr><th>Event</th><th>Matcher</th><th>Runs</th><th>File</th><th></th></tr></thead><tbody>
        ${h.hooks.map(hookRow).join("") || `<tr><td colspan="5" class="hint">No hooks of this profile.</td></tr>`}
        ${h.plugins.length ? `<tr class="hkgroup"><td colspan="5"><b>From plugins</b> <span class="hint">· read-only, the plugin manages them</span></td></tr>${h.plugins.map(hookRow).join("")}` : ""}
      </tbody></table></div>` : `<div class="hint">No hooks in this profile.</div>`}
      <div class="row-end"><span class="grow hint">Other hook types (prompt, agent, http) and extra keys are kept as they are: edit them in the advanced editor.</span><button class="btn primary" id="hk-add">Add hook…</button></div>
    </div></section>`;
}
// The form, again with what was typed when the server refuses it
async function hookDialog(title, v) {
  const h = S.set.hooks, ev = name => h.events.find(e => e.name === name);
  for (;;) {
    const p = modal({ title, sub: "Claude Code runs the command with the event's data as JSON on stdin. Exit code 2 blocks the action and shows Claude what the command printed.",
      body: `<div class="form">
        <label class="f">Event<select id="hk-event">${h.events.map(e => `<option value="${esc(e.name)}" ${e.name === v.event ? "selected" : ""}>${esc(e.name)}: ${esc(e.desc)}</option>`).join("")}</select></label>
        <label class="f">Matcher: a tool name or a pattern such as Edit|Write; empty runs it every time<input class="text" id="hk-matcher" list="hk-matchers" value="${esc(v.matcher || "")}" autocomplete="off" spellcheck="false"></label>
        <datalist id="hk-matchers"></datalist>
        <label class="f">Command<textarea class="text" id="hk-command" rows="3" spellcheck="false" placeholder="e.g. npx prettier --write &quot;$(jq -r .tool_input.file_path)&quot;">${esc(v.command || "")}</textarea></label>
        <div class="hkopts"><label class="f">Timeout (s)<input class="text" id="hk-timeout" type="number" min="1" step="1" value="${esc(v.timeout ?? "")}" placeholder="60"></label>
          <label class="f">Status message<input class="text" id="hk-status" value="${esc(v.statusMessage || "")}" placeholder="shown while it runs"></label>
          <label class="f">File<select id="hk-file">${["settings", "local"].map(k => `<option value="${k}" ${k === (v.file || "settings") ? "selected" : ""}>${k === "settings" ? "settings.json" : "settings.local.json"}</option>`).join("")}</select></label></div>
        <label class="c"><input type="checkbox" id="hk-async" ${v.async ? "checked" : ""}> Run in the background, without waiting for it</label></div>`,
      actions: [{ label: "Save hook", kind: "primary", value: "ok" }] });
    const bg = [...document.querySelectorAll(".modal-bg")].pop();
    const fill = () => { $("#hk-matchers", bg).innerHTML = (ev($("#hk-event", bg).value)?.matchers || []).map(m => `<option value="${esc(m)}">`).join(""); };
    $("#hk-event", bg).onchange = fill; fill();
    const res = await p;
    if (!res) return null;
    const g = id => $(id, res.el);
    v = { ...v, event: g("#hk-event").value, matcher: g("#hk-matcher").value.trim(), command: g("#hk-command").value.trim(),
          timeout: g("#hk-timeout").value, statusMessage: g("#hk-status").value.trim(), file: g("#hk-file").value, async: g("#hk-async").checked };
    try { await run(() => api("/api/hooks/save", { profile: S.set.profile, hook: v, at: v.at || null })); return true; } catch {}
  }
}
function bindHooks() {
  const st = S.set, h = st.hooks, pid = st.profile;
  if (!h || !$("#hk-sec")) return;
  const reload = async () => { st.hooks = await api("/api/hooks?profile=" + pid); const y = window.scrollY; renderSettings(); window.scrollTo(0, y); };
  $("#hk-add").onclick = async () => { if (await hookDialog("Add a hook", { event: "PostToolUse", matcher: "Edit|Write" })) reload(); };
  document.querySelectorAll("[data-hkedit]").forEach(b => b.onclick = async () => {
    const x = h.hooks[+b.dataset.hkedit];
    if (await hookDialog(`Edit the ${x.event} hook`, { event: x.event, matcher: x.matcher, command: x.text, timeout: x.timeout, statusMessage: x.status, file: x.file, async: x.async, at: hookAt(x) })) reload();
  });
  document.querySelectorAll("[data-hkdel]").forEach(b => b.onclick = async () => {
    const x = h.hooks[+b.dataset.hkdel];
    if (!(await confirmBox(`Delete the ${x.event} hook?`, `<code>${esc(x.text)}</code> stops running. The file goes to the backup first.`, "Delete", "danger"))) return;
    try { await run(() => api("/api/hooks/delete", { profile: pid, at: hookAt(x) })); } catch {}
    reload();
  });
  document.querySelectorAll("[data-hkcopy]").forEach(b => b.onclick = async () => {
    const x = h.hooks[+b.dataset.hkcopy];
    const to = await pickProfile("Copy hook", `<code>${esc(x.event)}</code>: <code>${esc(x.text)}</code> goes into the other profile's <code>settings.json</code>.`, pid, "Copy");
    if (to) { try { await run(() => api("/api/hooks/copy", { profile: pid, at: hookAt(x), to })); } catch {} }
  });
  document.querySelectorAll("[data-hkall]").forEach(b => b.onclick = () => {
    const x = h.hooks[+b.dataset.hkall];
    applyAll(`Copy the ${x.event} hook to every profile?`, `/api/hooks/copy-all/preview?profile=${encodeURIComponent(pid)}&${hookQuery(x)}`,
      `<code>${esc(x.text)}</code> goes into <code>settings.json</code> of every profile that does not run it yet.`,
      "Copy to all", () => api("/api/hooks/copy-all", { profile: pid, at: hookAt(x) }));
  });
}

// ---------- keyboard shortcuts ----------
// keybindings.json, edited whole as JSON, with the shortcuts it sets listed above it.
function keysSection() {
  const k = S.set.keys;
  if (!k) return "";
  const others = k.others.filter(o => o.count || !o.same);
  return `<section class="sec" id="kb-sec"><div class="h"><h2>Keyboard shortcuts</h2><span class="hint"><code>${esc(k.path)}</code>, the file <code>/keybindings</code> opens in Claude Code${k.exists ? "" : " · does not exist yet: Claude Code's default shortcuts apply, saving creates it"}</span>${k.shared ? `<span class="shared-note">shared with ${esc(S.profiles[0].label)}</span>` : ""}</div>
    <div class="b">
      ${k.error ? `<div class="danger-box" style="margin-bottom:10px">${esc(k.error)}: Claude Code ignores the file until it is fixed.</div>` : ""}
      ${k.warnings.length ? `<div class="danger-box" style="margin-bottom:10px">${k.warnings.map(esc).join("<br>")}</div>` : ""}
      ${k.rows.length ? `<div class="table" tabindex="0" role="region" aria-label="Shortcuts in the file"><table><thead><tr><th>Context</th><th>Keys</th><th>Action</th></tr></thead><tbody>${k.rows.map(r => `<tr><td>${esc(r.context)}</td><td><kbd>${esc(r.key)}</kbd></td><td>${r.action === null ? `<span class="hint">unbound</span>` : `<code>${esc(r.action)}</code>`}</td></tr>`).join("")}</tbody></table></div>` : ""}
      <textarea class="code" id="kb-text" spellcheck="false" style="min-height:160px;margin-top:10px" aria-label="keybindings.json">${esc(k.raw)}</textarea>
      <div class="hint" style="margin-top:6px">A block per context, <code>"key": "action"</code> in it; <code>null</code> unbinds a key, <code>"command:review"</code> runs <code>/review</code> (Chat context only). Contexts: ${k.contexts.map(c => `<code>${esc(c)}</code>`).join(", ")}.</div>
      ${others.length ? `<div class="hint" style="margin-top:6px">${others.map(o => `${esc(o.label)}: ${o.same ? "the same" : plural(o.count, "shortcut", "shortcuts")}`).join(" · ")}</div>` : ""}
      <div class="row-end"><span class="grow" id="kb-status" aria-live="polite"></span>
        ${k.exists ? `<button class="btn danger" id="kb-del">Remove file</button><button class="btn" id="kb-copy">Copy to…</button><button class="btn" id="kb-all">Apply to all…</button>` : ""}
        <button class="btn" id="kb-format">Format</button><button class="btn primary" id="kb-save">Save shortcuts</button></div>
    </div></section>`;
}
function bindKeys() {
  const st = S.set, pid = st.profile;
  if (!st.keys || !$("#kb-sec")) return;
  const reload = async () => { st.keys = await api("/api/keybindings?profile=" + pid); const y = window.scrollY; renderSettings(); window.scrollTo(0, y); };
  const raw = $("#kb-text"), status = $("#kb-status");
  const check = () => { try { const v = JSON.parse(raw.value); if (!v || !Array.isArray(v.bindings)) throw new Error('needs a "bindings" list'); status.textContent = "Valid JSON"; status.style.color = "var(--ok)"; return true; }
    catch (e) { status.textContent = e.message; status.style.color = "var(--err)"; return false; } };
  raw.oninput = check;
  $("#kb-format").onclick = () => { if (check()) raw.value = JSON.stringify(JSON.parse(raw.value), null, 2) + "\n"; };
  $("#kb-save").onclick = async () => { if (!check()) return; try { await run(() => api("/api/keybindings/save", { profile: pid, content: raw.value })); } catch { return; } reload(); };
  $("#kb-del") && ($("#kb-del").onclick = async () => {
    if (!(await confirmBox("Remove keybindings.json?", `${esc(label(pid))} goes back to Claude Code's default shortcuts. The file goes to the backup.`, "Remove", "danger"))) return;
    try { await run(() => api("/api/keybindings/delete", { profile: pid })); } catch {}
    reload();
  });
  $("#kb-copy") && ($("#kb-copy").onclick = async () => {
    const to = await pickProfile("Copy keyboard shortcuts", "The saved <code>keybindings.json</code> replaces the other profile's: its own goes to the backup.", pid, "Copy");
    if (to) { try { await run(() => api("/api/keybindings/copy", { profile: pid, to })); } catch {} reload(); }
  });
  $("#kb-all") && ($("#kb-all").onclick = async () => {
    if (await applyAll("Use these shortcuts in every profile?", `/api/keybindings/copy-all/preview?profile=${encodeURIComponent(pid)}`,
        `The <code>keybindings.json</code> saved in ${esc(label(pid))} replaces every other profile's.`, "Apply to all",
        () => api("/api/keybindings/copy-all", { profile: pid }))) reload();
  });
}

// ---------- theme ----------
// Dark unless another is picked: data-theme on <html>, which the CSS variables and the script in
// <head> read (it holds the same list of ids: keep them in step). "system" is neither light nor dark,
// so the CSS follows prefers-color-scheme: the system's appearance, live. The choice is kept in
// localStorage, per browser.
const THEMES = [["system", "System"], ["light", "Light"], ["dark", "Dark"]];
const themeName = v => THEMES.some(([k]) => k === v) ? v : "dark";
const themeLabel = v => THEMES.find(([k]) => k === v)[1];
const savedTheme = () => { try { return themeName(localStorage.getItem("cc-profiles.theme")); } catch { return "dark"; } };
function setTheme(v) {
  v = themeName(v);
  try { localStorage.setItem("cc-profiles.theme", v); } catch {}
  document.documentElement.setAttribute("data-theme", v);
}
// A theme's preview, in its own colors: the CSS variables apply to any element with data-theme.
// System shows Light and Dark side by side. Its "Aa" comes from the CSS, so it is not part of the
// button's visible text, which must match its accessible name ("Theme Dark").
const themeChip = k => k === "system" ? `<span class="tchips" aria-hidden="true">${themeChip("light")}${themeChip("dark")}</span>`
  : `<span class="tchip" data-theme="${k}" aria-hidden="true"><i></i></span>`;
const THEME_CHECK = `<svg class="tck" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 6 9 17l-5-5"/></svg>`;
// The picker in the About panel: a button with the current theme, and a menu of them all (System,
// then Light and Dark), each with its preview and a check on the current one.
function themePicker() {
  const cur = savedTheme();
  const item = (/** @type {string[]} */ t) => `<button role="menuitemradio" aria-checked="${t[0] === cur}" data-theme-set="${t[0]}" tabindex="-1">${themeChip(t[0])}<span class="tlab">${esc(t[1])}</span>${THEME_CHECK}</button>`;
  return `<button class="tbtn" id="ab-theme-btn" aria-haspopup="menu" aria-expanded="false" aria-labelledby="ab-theme-l ab-theme-btn">${themeChip(cur)}<span class="tname">${esc(themeLabel(cur))}</span><svg class="tchev" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg></button>
    <div class="tmenu" role="menu" aria-labelledby="ab-theme-l" hidden>${item(THEMES[0])}<div class="tsep" role="separator"></div>${THEMES.slice(1).map(item).join("")}</div>`;
}
function bindTheme(box) {
  const btn = $(".tbtn", box), menu = $(".tmenu", box);
  const items = () => [...menu.querySelectorAll("[role=menuitemradio]")];
  const outside = e => { if (!box.contains(e.target)) show(false); };
  function show(open, focusCurrent) {
    menu.hidden = !open; btn.setAttribute("aria-expanded", open);
    if (open) {
      menu.classList.remove("up");  // opens upward when the panel has no room below it
      const r = menu.getBoundingClientRect(), panel = box.closest(".db, .drawer") || document.body;
      if (r.bottom > Math.min(innerHeight, panel.getBoundingClientRect().bottom) && btn.getBoundingClientRect().top > r.height) menu.classList.add("up");
      document.addEventListener("click", outside, true);
      if (focusCurrent) ($("[aria-checked=true]", menu) || items()[0]).focus();
    } else document.removeEventListener("click", outside, true);
  }
  btn.onclick = () => show(menu.hidden, true);
  btn.onkeydown = e => { if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); show(true, true); } };
  menu.onclick = e => {
    const b = e.target.closest("[data-theme-set]");
    if (!b) return;
    const k = b.dataset.themeSet;
    setTheme(k);
    items().forEach(i => i.setAttribute("aria-checked", i.dataset.themeSet === k));
    $(".tchip, .tchips", btn).outerHTML = themeChip(k); $(".tname", btn).textContent = themeLabel(k);
    show(false); btn.focus();
  };
  menu.onkeydown = e => {
    const all = items(), i = all.indexOf(document.activeElement);
    const go = n => { e.preventDefault(); all[(n + all.length) % all.length].focus(); };
    if (e.key === "ArrowDown") go(i + 1);
    else if (e.key === "ArrowUp") go(i - 1);
    else if (e.key === "Home") go(0);
    else if (e.key === "End") go(all.length - 1);
    else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); show(false); btn.focus(); }  // not the About panel
    else if (e.key === "Tab") show(false);
  };
}
