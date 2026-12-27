// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Andrea Iannarone
// Smart Routing: the settings (a draft until saved), the rules, a task to try, the analytics.

const RT_ALL = "*";  // the global settings, which profiles follow unless they have their own
const RT_MODES = [["off", "Off", "Claude Code picks the models as it always did."],
  ["economy", "Economy", "Haiku for most tasks. Opus only for the hardest ones."],
  ["balanced", "Balanced", "The cheapest model that fits each task."],
  ["performance", "Performance", "Quality first: Sonnet and Opus for almost everything."]];
const RT_LEVELS = { simple: ["Simple tasks", "Searches, documentation, logs, mechanical edits"],
  standard: ["Standard tasks", "Features, fixes, tests, refactoring, code review"],
  complex: ["Complex tasks", "Architecture, security, bugs that others could not solve"] };
const RT_VERDICT = { done: "done", escalate: "not completed", blocked: "blocked" };
const rtClone = x => JSON.parse(JSON.stringify(x));
const rtModel = id => S.route.data.models.find(m => m.id === id)?.label || (id === "local" ? "Local model" : id);
const rtTarget = t => RT_LEVELS[t] ? `${RT_LEVELS[t][0]} → ${rtModel(S.route.draft.levels[t].model)}` : `Always ${rtModel(t)}`;
const rtDirty = () => !!S.route?.data && JSON.stringify(S.route.draft) !== JSON.stringify(S.route.data.settings);

async function loadRouting(scope) {
  const r = S.route, to = scope || r?.scope || RT_ALL, same = r?.data && r.scope === to, y = window.scrollY;
  if (!same) { S.route = { scope: to, data: null, draft: null, stats: null, days: r?.days || 30, error: null, tried: null, task: "" }; renderRouting(); }
  const now = S.route, dirty = same && rtDirty();
  try {
    const [data, stats, local] = await Promise.all([api("/api/routing?scope=" + encodeURIComponent(to)), rtStats(to, now.days), api("/api/local")]);
    if (S.route !== now) return;
    Object.assign(now, { data, stats, local, error: null, draft: dirty ? now.draft : rtClone(data.settings) });
  } catch (e) {
    if (S.route !== now) return;
    if (to !== RT_ALL && !S.profiles.some(p => p.id === to)) return loadRouting(RT_ALL);  // the profile was deleted
    now.error = e.message;
  }
  renderRouting();
  if (same) window.scrollTo(0, y);
}
const rtStats = (scope, days) => api(`/api/routing/stats?profile=${encodeURIComponent(scope === RT_ALL ? "all" : scope)}&days=${days}`);
window.addEventListener("beforeunload", e => { if (rtDirty()) { e.preventDefault(); e.returnValue = ""; } });

function renderRouting() {
  if (S.tab !== "routing") return;
  const r = S.route;
  const head = `<div class="ext-head rthead"><h2>Smart Routing</h2><span class="hint">Each task Claude gives to an agent runs on the cheapest model that can do it well.</span></div>
    <div class="useg"><div class="seg" role="group" aria-label="Settings of">${[[RT_ALL, "Global"], ...S.profiles.map(p => [p.id, p.label])].map(([id, l]) =>
    `<button data-rtscope="${esc(id)}" class="${r.scope === id ? "on" : ""}" aria-pressed="${r.scope === id}">${esc(l)}</button>`).join("")}</div>
    <span class="hint">${r.scope === RT_ALL ? "Every profile follows these settings, unless it has its own." : `How ${esc(label(r.scope))} gives tasks to the models.`}</span></div>`;
  if (r.error) $("#main").innerHTML = `${head}<div class="empty">${esc(r.error)}</div>`;
  else if (!r.data) $("#main").innerHTML = `${head}<div class="empty">${LOADER} Reading the routing settings…</div>`;
  else {
    const locked = !r.data.own;
    $("#main").innerHTML = `${head}${rtStatus()}${locked ? rtFollows() : rtSettings() + rtRules()}${rtTry()}
      ${locked ? "" : `<div class="savebar" id="rt-bar" hidden><span>Unsaved changes</span><span class="grow"></span><button class="btn" id="rt-cancel">Cancel</button><button class="btn primary" id="rt-save">Save changes</button></div>`}
      ${rtLocal()}${rtAnalytics()}${rtSupport()}`;
  }
  bindRouting();
}
function rtStatus() {
  const d = S.route.data, one = S.route.scope !== RT_ALL;
  const rows = d.profiles.filter(p => !one || p.id === S.route.scope);
  return `<div class="table rtstatus">${rows.map(p => `<div class="prow"><div class="txt"><div class="t">${badge(p.id)}
      <span class="badge ${p.enabled ? "b-none" : "b-default"}">${p.missing ? "folder missing" : p.enabled ? `on · ${esc(p.mode)}` : "off"}</span>
      ${p.problems.length ? `<span class="badge b-warn">${plural(p.problems.length, "thing to check", "things to check")}</span>` : p.enabled ? `<span class="m">✓ hooks and agents in place</span>` : ""}</div>
      ${p.problems.map(x => `<div class="m">! ${esc(x)}</div>`).join("")}</div>
      <span class="hint">${p.own ? "its own settings" : "follows the global settings"}</span></div>`).join("")}</div>
    ${d.error ? `<div class="danger-box rtgap">The hook had an error and let Claude Code go on without routing: <code>${esc(d.error)}</code></div>` : ""}`;
}
const rtFollows = () => `<section class="sec rtgap"><div class="h"><h2>Settings</h2><span class="hint">${esc(label(S.route.scope))} follows the global settings.</span></div>
  <div class="b row-end"><span class="grow hint">Give it settings of its own to change the mode, the models or the rules only here.</span><button class="btn" id="rt-own">Use its own settings</button></div></section>`;
function rtSettings() {
  const { data: d, draft: c, scope } = S.route, now = c.enabled ? c.mode : "off";
  const models = (sel, extra = "") => extra + d.models.map(m => `<option value="${m.id}" ${m.id === sel ? "selected" : ""}>${esc(m.label)}${c.excluded.includes(m.id) ? " (excluded)" : ""}</option>`).join("");
  const row = (title, help, value) => `<div class="srow rtrow"><div class="l"><b>${title}</b><span>${help}</span></div><div class="v">${value}</div></div>`;
  return `<section class="sec rtgap"><div class="h"><h2>Settings</h2><span class="hint">For the agents Claude starts. The model of the conversation itself never changes.</span>
      ${scope === RT_ALL ? "" : `<button class="btn small" id="rt-inherit">Follow the global settings</button>`}<button class="btn small" id="rt-reset">Restore defaults</button></div>
    ${row("Smart Routing", "Pick a model for each task by how hard it is", `<label class="switch"><input type="checkbox" id="rt-on" aria-label="Smart Routing" ${c.enabled ? "checked" : ""}><span></span></label>`)}
    ${row("Mode", RT_MODES.find(m => m[0] === now)[2], `<div class="seg" role="group" aria-label="Mode">${RT_MODES.map(([id, l]) => `<button data-rtmode="${id}" class="${now === id ? "on" : ""}" aria-pressed="${now === id}">${l}</button>`).join("")}</div>`)}
    ${row("Default model", "For a task that no rule recognises", `<select id="rt-default" aria-label="Default model">${models(c.default_model, `<option value="auto">By difficulty</option>`)}</select>`)}
    ${d.levels.map(lv => row(RT_LEVELS[lv][0], RT_LEVELS[lv][1], `<select data-rtlevel="${lv}" aria-label="Model for ${RT_LEVELS[lv][0].toLowerCase()}">${models(c.levels[lv].model)}</select>
      <select data-rteffort="${lv}" aria-label="Effort for ${RT_LEVELS[lv][0].toLowerCase()}"><option value="">The conversation's effort</option>${d.efforts.map(x => `<option value="${x}" ${x === c.levels[lv].effort ? "selected" : ""}>${x} effort</option>`).join("")}</select>`)).join("")}
    ${row("Automatic escalation", "When an agent cannot complete a task, the next try goes one model up", `<label class="switch"><input type="checkbox" id="rt-esc" aria-label="Automatic escalation" ${c.escalation ? "checked" : ""}><span></span></label>
      <label class="rtinline">at most <select id="rt-max" aria-label="Most escalations per task" ${c.escalation ? "" : "disabled"}>${Array.from({ length: d.max_escalations }, (_, i) => i + 1).map(n => `<option ${n === c.max_escalations ? "selected" : ""}>${n}</option>`).join("")}</select> per task</label>`)}
    ${row("Local tasks", S.route.local.settings ? `Claude may give read-only tasks, like searches and summaries, to ${esc(S.route.local.settings.model)} on this computer` : "Claude may give read-only tasks to a model on this computer. Set one up below, in Local model", `<label class="switch"><input type="checkbox" id="rt-local" aria-label="Local tasks" ${c.local ? "checked" : ""} ${S.route.local.settings || c.local ? "" : "disabled"}><span></span></label>`)}
    ${row("Excluded models", "Never used: the closest allowed one takes their tasks", d.models.map(m => `<label class="rtinline"><input type="checkbox" data-rtexcl="${m.id}" ${c.excluded.includes(m.id) ? "checked" : ""}> ${esc(m.label)}</label>`).join(""))}
  </section>`;
}
function rtRules() {
  const rules = S.route.draft.rules;
  return `<div class="ext-head"><h2>Rules</h2><span class="hint">The first rule that matches decides, from the top: the agent's name first, then the task's title, then its instructions. A difficulty can still go up or down with the task's content and the mode; “Always” a model is final.</span><button class="btn" id="rt-add">Add rule…</button></div>
    <div class="table rtrules" tabindex="0" role="region" aria-label="Rules"><table><thead><tr><th>On</th><th>Rule</th><th>Applies to</th><th>Goes to</th><th><span class="vh">Actions</span></th></tr></thead><tbody>${rules.map((x, i) => `
      <tr><td><label class="switch"><input type="checkbox" data-rtrule="${i}" aria-label="${esc(x.name)}" ${x.enabled ? "checked" : ""}><span></span></label></td><td><b>${esc(x.name)}</b></td>
      <td class="hint">${[...x.agents.map(a => `<code>${esc(a)}</code> agent`), ...x.words.slice(0, 5).map(esc)].join(", ")}${x.words.length > 5 ? ` and ${x.words.length - 5} more` : ""}</td>
      <td>${esc(rtTarget(x.target))}</td>
      <td class="acts"><button class="btn small" data-rtup="${i}" ${i ? "" : "disabled"} aria-label="Move ${esc(x.name)} up">↑</button><button class="btn small" data-rtdown="${i}" ${i < rules.length - 1 ? "" : "disabled"} aria-label="Move ${esc(x.name)} down">↓</button><button class="btn small" data-rtedit="${i}" aria-label="Edit ${esc(x.name)}">Edit…</button><button class="btn small danger" data-rtdel="${i}" aria-label="Delete ${esc(x.name)}">Delete</button></td></tr>`).join("")
      || `<tr><td colspan="5" class="hint">No rules: every task goes by its content, or to the default model.</td></tr>`}</tbody></table></div>`;
}
const rtTry = () => `<section class="sec rtgap"><div class="h"><h2>Try a task</h2><span class="hint">Shows the decision with the settings above, saved or not. Nothing is started, and no tokens are used.</span></div>
  <div class="b"><form class="rttry" id="rt-try"><input class="text" id="rt-task" aria-label="Task" placeholder="e.g. Fix the login redirect" value="${esc(S.route.task)}" autocomplete="off"><button class="btn">Try</button></form>
  <div id="rt-tried" aria-live="polite">${rtTried()}</div></div></section>`;
function rtTried() {
  const t = S.route.tried; if (!t) return "";
  return `<p><b>${esc(rtModel(t.model))}</b>${t.level ? ` · ${esc(t.level)} task` : ""}${t.points === null ? "" : ` · ${plural(t.points, "point", "points")}`}</p>
    <p class="hint">${t.reasons.map(esc).join(" · ")}${S.route.draft.enabled ? "" : " · Smart Routing is off: this is what it would do"}</p>`;
}
function rtAnalytics() {
  const { stats: d, days, scope } = S.route, pct = x => x === null ? "–" : Math.round(x * 100) + "%", n = x => x.toLocaleString("en-US");
  const head = `<div class="ext-head"><h2>Analytics</h2><span class="hint">Kept only on this computer, in <code>~/.cc-profiles/routing</code>: titles and numbers, never a task's instructions.</span>
    <div class="seg small" role="group" aria-label="Period">${[7, 14, 30, 90].map(x => `<button data-rtdays="${x}" class="${days === x ? "on" : ""}" aria-pressed="${days === x}">${x} days</button>`).join("")}</div>
    <button class="btn small" id="rt-clear" ${d.history.length ? "" : "disabled"}>Clear history…</button></div>`;
  if (!d.history.length) return `${head}<div class="table"><div class="empty">No tasks in the last ${days} days. Each agent Claude starts while Smart Routing is on appears here.</div></div>`;
  const s = d.savings, t = d.tokens, total = d.chosen.reduce((a, x) => a + x.tasks, 0);
  const saved = !s.compared ? "–" : (s.saved < 0 ? "−" : "") + usd(Math.abs(s.saved));
  return `${head}
    <div class="ucards">
      <div class="ucard"><b>${n(d.tasks)}</b><span>${d.tasks === 1 ? "task" : "tasks"} given to a model${d.stopped ? `, ${d.stopped} stopped` : ""} · measured</span></div>
      <div class="ucard"><b>${n(d.escalations)}</b><span>${d.escalations === 1 ? "escalation" : "escalations"} · measured</span></div>
      <div class="ucard"><b>${pct(d.success)}</b><span>completed, by the agents' own word (${d.done} of ${d.reports})</span></div>
      <div class="ucard"><b>${tok(t.input + t.cache_write + t.cache_read)}</b><span>input tokens, ${tok(t.output)} output · measured on ${plural(d.measured, "task", "tasks")}</span></div>
      <div class="ucard"><b>${saved}</b><span>${s.saved < 0 ? "extra cost" : "saved"}${s.share === null || !s.compared ? "" : ` (${pct(Math.abs(s.share))})`} · estimate</span></div>
    </div>
    <p class="hint">Saving = the same tokens at the price of the conversation's model, which agents use without routing (${usd(s.baseline)}), less what every try cost (${usd(s.cost)}), at Anthropic's list prices checked ${esc(d.prices_checked)}, on the ${plural(s.compared, "task", "tasks")} where both are known. Another model would have used more or fewer tokens, so it is an estimate. Tasks on a local model have no list price and are left out. It says nothing about the limits of a Pro or Max plan.</p>
    <div class="rtdist" role="group" aria-label="Tasks per model">${d.chosen.map(x => `<div><span>${esc(rtModel(x.model))}</span><span class="rtbar"><i style="width:${(x.tasks / total * 100).toFixed(1)}%"></i></span><span class="nums">${n(x.tasks)} · ${pct(x.tasks / total)}</span></div>`).join("")}</div>
    ${d.models.length ? `<div class="ext-head"><h2>Tokens per model</h2><span class="hint">measured, from the agents' own conversations</span></div>
    <div class="table" tabindex="0" role="region" aria-label="Tokens per model"><table><thead><tr><th>Model</th><th class="r">Agents</th><th class="r">Input</th><th class="r">Output</th><th class="r">Cache write</th><th class="r">Cache read</th><th class="r">Estimated cost</th></tr></thead><tbody>${d.models.map(m => `
      <tr><td><code>${esc(m.model)}</code></td><td class="r">${n(m.agents)}</td><td class="r">${tok(m.input)}</td><td class="r">${tok(m.output)}</td><td class="r">${tok(m.cache_write)}</td><td class="r">${tok(m.cache_read)}</td><td class="r">${m.cost === null ? `<span class="hint">no list price</span>` : usd(m.cost)}</td></tr>`).join("")}</tbody></table></div>` : ""}
    <div class="ext-head"><h2>Decisions</h2><span class="hint">the last ${d.history.length}, newest first</span></div>
    <div class="table rthist" tabindex="0" role="region" aria-label="Decisions"><table><thead><tr><th>When</th><th>Task</th>${scope === RT_ALL ? "<th>Profile</th>" : ""}<th>Model</th><th>Result</th><th class="r">Tokens</th><th class="r">Estimated cost</th></tr></thead><tbody>${d.history.map(h => `
      <tr><td class="nums">${when(h.t)}</td><td>${esc(h.title) || `<span class="hint">no title</span>`}<div class="hint">${h.reasons.map(esc).join(" · ")}</div></td>${scope === RT_ALL ? `<td>${badge(h.profile)}</td>` : ""}
      <td>${h.action === "stop" ? `<span class="hint">not started</span>` : esc(rtModel(h.model))}${h.escalation && h.action !== "stop" ? ` <span class="badge b-none">escalation ${h.escalation}</span>` : ""}</td>
      <td>${h.action === "stop" ? "stopped" : RT_VERDICT[h.verdict] || `<span class="hint">not said</span>`}${h.why ? `<div class="hint">${esc(h.why)}</div>` : ""}</td>
      <td class="r">${h.tokens === null ? "–" : tok(h.tokens)}</td><td class="r">${h.cost === null ? "–" : usd(h.cost)}</td></tr>`).join("")}</tbody></table></div>`;
}
function rtLocal() {
  const d = S.route.local, s = d.settings, live = s && d.servers.find(x => x.url === s.url);
  const missing = !s ? "" : live.error ? `${live.error}: start it, or simple tasks go to the agents` : live.models.includes(s.model) ? "" : `The server no longer has ${s.model}`;
  const found = d.servers.filter(x => !x.error);
  return `<section class="sec rtgap"><div class="h"><h2>Local model</h2><span class="hint">A model on this computer, through Ollama or LM Studio. One for every profile. It uses none of your plan.</span>
      ${s ? `<button class="btn small" id="rl-check">Check</button><button class="btn small danger" id="rl-remove">Remove…</button>` : ""}<button class="btn small" id="rl-edit">${s ? "Change…" : "Set up…"}</button></div>
    <div class="b">${s ? `<p><b>${esc(s.model)}</b> · ${tok(s.context)} tokens of context · <code>${esc(s.url)}</code> · tasks run in ${esc(d.harnesses.find(h => h.id === s.harness).label)} <span class="badge ${missing ? "b-warn" : "b-none"}">${missing ? "not available" : "server on"}</span></p>
      ${missing ? `<p class="hint">! ${esc(missing)}.</p>` : ""}
      <p class="hint">${s.command ? `A whole session on it: <code>${esc(s.command)}</code>${d.launcher_ok ? "" : ", but the command is missing: click Change…, then Save"}. It has a folder of its own, <code>${esc(d.folder)}</code>, without your sign-ins, skills or memories.` : "No command for a whole session: add one with Change…"}</p>`
      : `<p class="hint">${found.length ? `Found ${found.map(x => `${esc(x.name)} with ${plural(x.models.length, "model", "models")}`).join(" and ")}.` : "No model server answers. Start Ollama or LM Studio, download a model there, then set it up here."}</p>`}
    <div id="rl-result" aria-live="polite"></div></div></section>`;
}
async function rtLocalEdit() {
  try { S.route.local = await api("/api/local"); } catch (e) { return toast(e.message, "", true); }  // a server may have started since
  const d = S.route.local, s = d.settings, first = d.servers.find(x => x.models.length);
  let x = s ? { ...s } : { url: first?.url || d.servers[0].url, model: first?.models[0] || "", context: d.context, command: d.command, harness: "claude" };
  for (;;) {
    const res = await modal({ title: s ? "Change the local model" : "Set up a local model", sub: "The server must be on this computer. cc-profiles does not download models or start the server.",
      body: `<div class="form"><label class="f">Server<input class="text" id="rl-url" list="rl-urls" value="${esc(x.url)}" autocomplete="off" spellcheck="false"></label>
        <datalist id="rl-urls">${d.servers.map(v => `<option value="${esc(v.url)}">${esc(v.name)}</option>`).join("")}</datalist>
        <label class="f">Model<input class="text" id="rl-model" list="rl-models" value="${esc(x.model)}" placeholder="e.g. qwen3.5:9b" autocomplete="off" spellcheck="false"></label>
        <datalist id="rl-models">${d.servers.flatMap(v => v.models.map(m => `<option value="${esc(m)}">${esc(v.name)}</option>`)).join("")}</datalist>
        <label class="f">Context, in tokens: the same as in the server's settings<input class="text" id="rl-context" type="number" min="16384" step="1024" value="${x.context}"></label>
        <label class="f">Local tasks run in<select id="rl-harness">${d.harnesses.map(h => `<option value="${h.id}" ${h.id === x.harness ? "selected" : ""} ${h.installed || h.id === x.harness ? "" : "disabled"}>${esc(h.label)}${h.installed ? "" : " (not installed)"}</option>`).join("")}</select></label>
        <label class="f">Command for a whole Claude Code session (empty for none)<input class="text" id="rl-command" value="${esc(x.command)}" autocomplete="off" spellcheck="false"></label></div>`,
      actions: [{ label: "Save", kind: "primary", value: "ok" }] });
    if (!res) return;
    const v = id => $(id, res.el).value.trim();
    x = { url: v("#rl-url"), model: v("#rl-model"), context: +v("#rl-context"), command: v("#rl-command"), harness: v("#rl-harness") };
    if (await run(() => api("/api/local/save", x)).catch(() => null)) return loadRouting();
  }
}
async function rtLocalCheck(b) {
  const s = S.route.local.settings, r = S.route, show = html => { if (S.route === r && $("#rl-result")) $("#rl-result").innerHTML = html; };
  b.disabled = true; show(`<p class="hint">${LOADER} Asking the model. The first answer can take a minute or more, while it loads.</p>`);
  try {
    const c = await api(`/api/local/check?url=${encodeURIComponent(s.url)}&model=${encodeURIComponent(s.model)}&context=${s.context}`);
    show(c.error ? `<p>✕ ${esc(c.error)}</p>` : `<p>${c.ok ? "✓ It answers and uses tools" : "! It answers, with something to fix"} · ${c.seconds} s${c.context ? ` · ${tok(c.context)} tokens of context` : ""}</p>${c.problems.map(p => `<p class="hint">! ${esc(p)}.</p>`).join("")}`);
  } catch (e) { show(`<p>✕ ${esc(e.message)}</p>`); }
  b.disabled = false;
}
function rtSupport() {
  const d = S.route.data;
  return `<div class="ext-head"><h2>What your Claude Code supports</h2><span class="hint">${d.version ? `installed: ${esc(d.version)}` : "Claude Code was not found"} · routing was tested on ${esc(d.checked_version)}</span></div>
    <div class="table"><table><tbody>${d.support.map(x => `<tr><td>${x.ok ? "✓ Supported" : x.min ? `✕ From ${esc(x.min)}` : "✕ Not possible"}</td><td><b>${esc(x.name)}</b></td><td class="hint">${esc(x.note)}</td></tr>`).join("")}</tbody></table></div>`;
}

// ---------- actions ----------
function rtDraw() {  // a change to the draft: drawn in place, with the focus where it was
  const y = window.scrollY, el = document.activeElement;
  S.route.tried = null;
  renderRouting(); window.scrollTo(0, y); refocus(el);
}
async function rtDiscard() {
  return !rtDirty() || confirmBox("Discard the changes?", `The changes to the routing settings of ${S.route.scope === RT_ALL ? "every profile" : esc(label(S.route.scope))} are not saved yet.`, "Discard");
}
async function rtDo(fn) {
  const r = await run(fn).catch(() => null);
  if (!r) return;
  S.route.draft = rtClone(S.route.data.settings);  // nothing unsaved is left: read what is on disk
  return loadRouting();
}
async function rtSave() {
  const { data: d, draft: c, scope } = S.route;
  if (c.enabled && !d.settings.enabled) {  // the first write into Claude Code's own files: say what goes where
    const who = d.profiles.filter(p => !p.missing && (scope === RT_ALL ? !p.own : p.id === scope));
    if (!(await confirmBox("Turn on Smart Routing?", `In ${who.map(p => esc(p.label)).join(", ") || "no profile yet: each has its own settings"}, cc-profiles adds:<br><br>
      · five hooks to <code>settings.json</code>, next to yours<br>· three agents: <code>cc-simple</code>, <code>cc-standard</code> and <code>cc-complex</code><br><br>
      Turning it off removes them. Open sessions get everything when they restart.`, "Turn on"))) return;
  }
  return rtDo(() => api("/api/routing/save", { scope, settings: c }));
}
async function rtRule(i) {
  const c = S.route.draft, old = i === null ? { name: "", target: "standard", words: [], agents: [], enabled: true } : c.rules[i];
  let x = old;
  for (;;) {
    const res = await modal({ title: i === null ? "Add a rule" : "Edit the rule", sub: "It applies when one of the words is in the task, or when Claude starts one of the agents.",
      body: `<div class="form"><label class="f">Name<input class="text" id="rr-name" maxlength="60" value="${esc(x.name)}" placeholder="e.g. Database migrations" autocomplete="off"></label>
        <label class="f">Goes to<select id="rr-target">${[...S.route.data.levels, ...S.route.data.models.map(m => m.id)].map(t => `<option value="${t}" ${t === x.target ? "selected" : ""}>${esc(rtTarget(t))}</option>`).join("")}</select></label>
        <label class="f">Words or phrases, one per line. A * at the end matches any ending: migrat*. A ^ at the start matches only the first words of the title: ^find<textarea id="rr-words" rows="5" spellcheck="false">${esc(x.words.join("\n"))}</textarea></label>
        <label class="f">Agents, separated by commas (optional)<input class="text" id="rr-agents" value="${esc(x.agents.join(", "))}" placeholder="e.g. Explore" autocomplete="off" spellcheck="false"></label></div>`,
      actions: [{ label: i === null ? "Add" : "Apply", kind: "primary", value: "ok" }] });
    if (!res) return;
    const list = (id, sep) => $(id, res.el).value.split(sep).map(w => w.trim()).filter(Boolean);
    x = { ...old, name: $("#rr-name", res.el).value.trim(), target: $("#rr-target", res.el).value, words: list("#rr-words", "\n"), agents: list("#rr-agents", ",") };
    if (x.name && (x.words.length || x.agents.length)) break;
    toast(x.name ? "Write at least one word or one agent" : "Give the rule a name", "", true);
  }
  if (i === null) c.rules.unshift(x); else c.rules[i] = x;  // a new rule first, so that it wins over the general ones
  rtDraw();
}
function bindRouting() {
  const r = S.route, c = r.draft, on = (sel, ev, fn) => document.querySelectorAll(sel).forEach(el => { el[ev] = () => fn(el); });
  on("[data-rtscope]", "onclick", async b => { if (b.dataset.rtscope !== r.scope && await rtDiscard()) loadRouting(b.dataset.rtscope); });
  if (!r.data || r.error) return;
  const bar = $("#rt-bar"); if (bar) bar.hidden = !rtDirty();
  const change = fn => el => { fn(el); rtDraw(); };
  on("#rt-on", "onchange", change(el => { c.enabled = el.checked; }));
  on("[data-rtmode]", "onclick", change(b => { c.enabled = b.dataset.rtmode !== "off"; if (c.enabled) c.mode = b.dataset.rtmode; }));
  on("#rt-default", "onchange", change(el => { c.default_model = el.value; }));
  on("[data-rtlevel]", "onchange", change(el => { c.levels[el.dataset.rtlevel].model = el.value; }));
  on("[data-rteffort]", "onchange", change(el => { c.levels[el.dataset.rteffort].effort = el.value; }));
  on("#rt-esc", "onchange", change(el => { c.escalation = el.checked; }));
  on("#rt-local", "onchange", change(el => { c.local = el.checked; }));
  on("#rl-edit", "onclick", rtLocalEdit);
  on("#rl-check", "onclick", rtLocalCheck);
  on("#rl-remove", "onclick", async () => {
    if (await confirmBox("Remove the local model?", "cc-profiles forgets its settings and removes its command. The model stays in the server, and the backup keeps the settings.", "Remove", "danger")
        && await run(() => api("/api/local/remove", {})).catch(() => null)) loadRouting();
  });
  on("#rt-max", "onchange", change(el => { c.max_escalations = +el.value; }));
  on("[data-rtexcl]", "onchange", change(() => { c.excluded = [...document.querySelectorAll("[data-rtexcl]")].filter(x => x.checked).map(x => x.dataset.rtexcl); }));
  on("[data-rtrule]", "onchange", change(el => { c.rules[+el.dataset.rtrule].enabled = el.checked; }));
  on("[data-rtup]", "onclick", change(b => { const i = +b.dataset.rtup; c.rules.splice(i - 1, 0, ...c.rules.splice(i, 1)); }));
  on("[data-rtdown]", "onclick", change(b => { const i = +b.dataset.rtdown; c.rules.splice(i + 1, 0, ...c.rules.splice(i, 1)); }));
  on("[data-rtdel]", "onclick", change(b => { c.rules.splice(+b.dataset.rtdel, 1); }));  // only the draft: Cancel brings it back
  on("[data-rtedit]", "onclick", b => rtRule(+b.dataset.rtedit));
  on("#rt-add", "onclick", () => rtRule(null));
  on("#rt-cancel", "onclick", () => { r.draft = rtClone(r.data.settings); rtDraw(); });
  on("#rt-save", "onclick", rtSave);
  on("#rt-own", "onclick", () => rtDo(() => api("/api/routing/inherit", { scope: r.scope, inherit: false })));
  on("#rt-inherit", "onclick", async () => {
    if (await confirmBox("Follow the global settings?", `The settings ${esc(label(r.scope))} has of its own, rules included, are dropped. The backup keeps them.`, "Follow the global settings"))
      rtDo(() => api("/api/routing/inherit", { scope: r.scope, inherit: true }));
  });
  on("#rt-reset", "onclick", async () => {
    if (await confirmBox("Restore the defaults?", "Mode, models, effort, escalation and rules go back to what cc-profiles ships with. On or off stays as it is saved. The backup keeps the current ones.", "Restore defaults"))
      rtDo(() => api("/api/routing/reset", { scope: r.scope }));
  });
  on("#rt-clear", "onclick", async () => {
    if (await confirmBox("Clear the history?", `The decisions of ${r.scope === RT_ALL ? "every profile" : esc(label(r.scope))}, of any period, go to a backup.`, "Clear history", "danger")
        && await run(() => api("/api/routing/clear", { scope: r.scope === RT_ALL ? "all" : r.scope })).catch(() => null)) loadRouting();
  });
  on("[data-rtdays]", "onclick", async b => {
    r.days = +b.dataset.rtdays;
    try { r.stats = await rtStats(r.scope, r.days); } catch (e) { return toast(e.message, "", true); }
    if (S.route === r) rtDraw();
  });
  $("#rt-task").oninput = e => { r.task = e.target.value; };
  $("#rt-try").onsubmit = async e => {
    e.preventDefault();
    try { r.tried = await api("/api/routing/try", { settings: c, task: r.task }); } catch (x) { return toast(x.message, "", true); }
    if (S.route === r && $("#rt-tried")) $("#rt-tried").innerHTML = rtTried();
  };
}
