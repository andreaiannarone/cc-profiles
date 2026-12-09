// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Andrea Iannarone
// Remote machines: Claude Code on another computer, reached with ssh (remotes.py).

// The section under Your profiles in the Profiles tab: one row per remote machine.
function remotesHtml() {
  const x = S.remotes;
  if (!x) return "";
  const row = r => `<div class="prow"><div class="txt">
      <div class="t">${esc(r.label)} <span class="badge b-none">remote</span></div>
      <div class="m"><code>${esc(r.command)}</code> · <code title="Sends the image you copied, or the files you name, to ${esc(r.host)}, and puts its path there in the clipboard">${esc(r.paste)}</code> · <code>ssh ${esc(r.host)}</code> · <span title="The tmux session of this computer there: tmux attach -t ${esc(r.session)} picks it up from another one">tmux session <code>${esc(r.session)}</code></span>${r.launcher_ok ? "" : ` · <span class="issue">its commands are missing in ${esc(x.launcher_dir)}: remove it and add it again</span>`}</div>
      <div class="acct none" data-rcheck-out="${esc(r.id)}" hidden></div></div>
    <div class="acts"><button class="btn small" data-rcheck="${esc(r.id)}">Check</button>
      <button class="btn small" data-ropen="${esc(r.id)}">Open in terminal</button>
      <button class="btn small danger" data-rdel="${esc(r.id)}">Remove…</button></div></div>`;
  return `<div class="ext-head"><h2 class="section-title" style="margin:0">Remote machines</h2>
      <span class="hint">Claude Code on another computer, through ssh: it works on that computer's files, with its own sign-in. It runs inside tmux when the computer has it, so a dropped connection does not stop it; each of your computers gets a session of its own there. Pasted images stay here: <code>…-paste</code> sends the one you copied, and puts its path there in the clipboard.</span>
      <button class="btn" id="r-add">Add remote machine…</button></div>
    ${x.remotes.length ? `<div class="table">${x.remotes.map(row).join("")}</div>` : ""}`;
}

function wireRemotes() {
  const x = S.remotes;
  if (!x) return;
  $("#r-add")?.addEventListener("click", () => newProfile("remote"));
  document.querySelectorAll("[data-ropen]").forEach(b => b.onclick = async () => {
    try { await run(() => api("/api/remotes/open", { id: b.dataset.ropen })); } catch {}
  });
  document.querySelectorAll("[data-rcheck]").forEach(b => b.onclick = async () => {
    const out = $(`[data-rcheck-out="${b.dataset.rcheck}"]`);
    out.hidden = false; out.className = "acct none"; out.textContent = "Connecting…"; b.disabled = true;
    let r;
    try { r = await api("/api/remotes/check?id=" + encodeURIComponent(b.dataset.rcheck)); }
    catch (e) { out.textContent = e.message; return; }
    finally { b.disabled = false; }
    if (!r.reach) {
      out.className = "acct"; out.innerHTML = `<span class="badge b-warn">not reached</span> ${esc(r.error)}${r.hint ? `<br>${esc(r.hint)}` : ""}`;
    } else if (r.error) {
      out.className = "acct"; out.innerHTML = `<span class="badge b-warn">check failed</span> ${esc(r.error)}`;
    } else if (!r.claude) {
      out.className = "acct"; out.innerHTML = `<span class="badge b-warn">no Claude Code</span> Reached, but <code>claude</code> is not installed there: install it with <code>curl -fsSL https://claude.ai/install.sh | bash</code>.`;
    } else {
      out.className = "acct"; out.innerHTML = `<span class="okmark">✓</span> Reached: Claude Code is <code>${esc(r.claude)}</code>`
        + (r.tmux ? `, tmux is there.` : `. tmux is not installed: a dropped connection will stop the session (install it with <code>brew install tmux</code> or <code>apt install tmux</code>).`);
    }
  });
  document.querySelectorAll("[data-rdel]").forEach(b => b.onclick = async () => {
    const r = x.remotes.find(y => y.id === b.dataset.rdel);
    if (!(await confirmBox(`Remove ${r.label}?`, `The command <code>${esc(r.command)}</code> goes to the backup. Nothing changes on ${esc(r.host)}: its Claude Code, projects and sign-in stay there.`, "Remove", "danger"))) return;
    try { await run(() => api("/api/remotes/delete", { id: r.id })); } catch {}
    loadSharing();
  });
}

// The fields of a remote machine, in New profile (On another computer)
const remoteSub = x => `Adds a command in <code>${esc(x.launcher_dir)}</code> that signs in to the computer with ssh and starts Claude Code there, and one ending in <code>-paste</code> that sends it the image you copied. Sign in to Claude Code on that computer once, with <code>claude</code>: your sign-in here is never copied.`;
function remoteFieldsHtml(x) {
  return `<label class="f">Name<input class="text" id="r-label" placeholder="e.g. Station"></label>
      <label class="f">Host<input class="text" id="r-host" list="r-hosts" placeholder="${esc(x.hosts[0] || "e.g. me@station.local")}" autocomplete="off" spellcheck="false"></label>
      <datalist id="r-hosts">${x.hosts.map(h => `<option value="${esc(h)}">`).join("")}</datalist>
      <div class="hint">${x.hosts.length ? `A <code>Host</code> from <code>~/.ssh/config</code>, or <code>user@host</code>.` : `<code>user@host</code>, or a <code>Host</code> you add to <code>~/.ssh/config</code>.`} ssh must sign in without asking for a password: use a key, in the SSH agent if it has a passphrase.</div>
      <label class="f">Command<input class="text" id="r-cmd" placeholder="e.g. claude-station" spellcheck="false"></label>
      ${x.ssh ? "" : `<div class="hint issue">ssh is not installed on this computer.</div>`}`;
}
function wireRemoteFields() {
  const slug = v => v.toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 30);
  const L = $("#r-label"), C = $("#r-cmd"); let touched = false;
  L.oninput = () => { if (!touched) C.value = L.value ? "claude-" + slug(L.value) : ""; };
  C.oninput = () => { touched = true; };
}
async function submitRemote(el) {
  const v = sel => $(sel, el).value;
  try { await run(() => api("/api/remotes/add", { label: v("#r-label"), host: v("#r-host"), command: v("#r-cmd") })); } catch { return; }
  if (S.tab === "profiles") loadSharing();
}
