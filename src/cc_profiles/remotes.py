# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Andrea Iannarone
"""cc-profiles: remote machines (Claude Code running on another computer, reached with ssh)."""

import glob
import os
import re
import shlex
import socket
import subprocess
import sys

from .core import (CONFIG_FILE, HOME, LAUNCHER_DIR, LAUNCHER_MARK, ApiError, Backup, check_label, find_tool,
                   load_config, pretty, profiles, tool_env, write_json)
from .launchers import command_conflict, is_our_launcher, launcher_dir_in_path, launcher_path, write_launcher
from .terminal import open_script

# ---------------------------------------------------------------------------
# Remote machines
# ---------------------------------------------------------------------------
# A remote is a command, like a profile's launcher, that signs in to another computer with ssh
# and starts Claude Code there, inside tmux when it is installed: a dropped connection leaves the
# session running, and the next start goes back into it. Each computer has a tmux session of its
# own there (claude-<this computer's name>), so two computers reaching the same one work side by
# side instead of sharing one screen. Claude Code works on that computer's
# files, with its own sign-in: nothing is copied between the two, and cc-profiles keeps only the
# name, the host and the command (the "remotes" key of config.json), plus the launcher in
# ~/.local/bin with LAUNCHER_MARK. The host is a name from ~/.ssh/config or [user@]host: never an
# option for ssh (no leading dash), and always passed after `--`.
HOST = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.@-]{0,120}")
LEGACY_SESSION = "claude"  # before 0.9.3, the one tmux session every computer shared
_name = {}


def computer_name():
    """This computer's name, stable across networks: on a Mac, the one of System Settings → Sharing
    (LocalHostName), since gethostname() there is often whatever the network's DHCP hands out
    (Host-006.homenet…), which would change the session at every new network."""
    if "name" not in _name:
        name = os.environ.get("CC_PROFILES_COMPUTER_NAME", "")  # tests: a fixed name
        if not name and sys.platform == "darwin":
            try:
                p = subprocess.run(["scutil", "--get", "LocalHostName"], capture_output=True, text=True, timeout=5)
                name = p.stdout.strip() if p.returncode == 0 else ""
            except (OSError, subprocess.SubprocessError):
                name = ""
        _name["name"] = name or socket.gethostname()
    return _name["name"]


def session_name():
    """The tmux session of this computer on the remote one: claude-<name>, without the domain;
    letters, digits, - and _ only (tmux refuses . and :, and the name goes into a shell line)."""
    name = re.sub(r"[^a-z0-9_]+", "-", computer_name().split(".")[0].lower())[:40].strip("-")
    return f"claude-{name}" if name else LEGACY_SESSION


# What runs on the remote computer goes through the user's login shell there, which may be fish:
# only syntax that sh, bash, zsh and fish (3.0+) all read: no ${…}, no if/then/fi, no braces, no bare =word.
def remote_shell(session):
    """Starts Claude Code in this computer's tmux session there, or alone without tmux. Run in a login,
    interactive shell (where ~/.local/bin and the rest of the PATH are set: a plain `ssh host cmd` often
    does not find claude). The session every computer shared before 0.9.3 becomes the one of the
    first computer to come back while nobody is in it, so the conversation running there is kept."""
    s, old = session, LEGACY_SESSION
    # targets in double quotes: zsh expands a word starting with = to a command's path
    adopt = (f'tmux has-session -t "={s}" 2>/dev/null || tmux if-shell -F -t "={old}" '
             f"'#{{session_attached}}' '' 'rename-session -t ={old} {s}' 2>/dev/null; " if s != old else "")
    return f"command -v tmux >/dev/null 2>&1 || exec claude; {adopt}exec tmux new-session -A -s {s} claude"


CHECK_DONE = "cc-profiles: checked"
CHECK = ("command -v claude || echo 'claude: missing'; command -v tmux || echo 'tmux: missing'; "
         f"echo '{CHECK_DONE}'")


def ssh_binary():
    return os.environ.get("CC_PROFILES_SSH_BINARY") or find_tool("ssh")  # tests: a fake ssh


def remote_command(inner):
    """What ssh runs on the remote computer: inner, in the user's login shell there. sshd runs it with
    that shell, so it is plain $SHELL (fish does not read ${SHELL:-…}); sshd always sets SHELL."""
    return "exec $SHELL -lic " + shlex.quote(inner)


TIMEOUT = 10  # seconds for ssh to reach the computer: a computer that is off fails fast instead of after minutes


def ssh_run(host, label):
    """Shell lines that start Claude Code on host and, when that fails, say why in words. ssh exits with
    255 for its own failures (host, network, sign-in); 127 is the remote shell not finding claude."""
    q = shlex.quote(host)
    return (f"ssh -o ConnectTimeout={TIMEOUT} -t -- {q} {shlex.quote(remote_command(remote_shell(session_name())))}\n"
            "code=$?\n"
            'if [ "$code" -eq 255 ]; then\n'
            f"  echo {shlex.quote(f'Could not reach {host}. In cc-profiles, Profiles → Remote machines → {label} → Check says what is wrong.')} >&2\n"
            'elif [ "$code" -eq 127 ]; then\n'
            f"  echo {shlex.quote(f'Claude Code was not found on {host}: install it there with curl -fsSL https://claude.ai/install.sh | bash')} >&2\n"
            "fi\n")  # the name is the user's: quoted, so $ or ` in it is only text


def remote_script(host, label):
    return (f"#!/bin/sh\n{LAUNCHER_MARK} (remote: {label}). Safe to delete.\n"
            + ssh_run(host, label) + 'exit "$code"\n')


PASTE_DIR = "~/.cache/cc-profiles-images"  # on the remote computer: private (700), files older than a week go


def paste_command(command):
    return f"{command}-paste"


def paste_script(host, label):
    """<command>-paste: images for Claude Code on the remote computer. The files given, or the image in the
    clipboard, are copied there with scp; their paths there go to the clipboard, to paste into Claude Code."""
    q = shlex.quote(host)
    # sh, bash, zsh and fish alike: no braces, no subshell
    prep = (f"mkdir -p {PASTE_DIR} && chmod 700 {PASTE_DIR} && find {PASTE_DIR} -type f -mtime +7 -delete; "
            f"cd {PASTE_DIR} && pwd")
    return f"""#!/bin/sh
{LAUNCHER_MARK} (remote: {label}, paste). Safe to delete.
# Sends images to {host} for Claude Code there: the files given, or the image in the clipboard.
# Their paths on {host} go to the clipboard: paste them into Claude Code.
tmp=$(mktemp -d) || exit 1
trap 'rm -rf "$tmp"' EXIT
stamp=$(date +%Y%m%d-%H%M%S)
if [ $# -eq 0 ]; then
  f="$tmp/clipboard-$stamp.png"
  if command -v pngpaste >/dev/null 2>&1; then pngpaste "$f" >/dev/null 2>&1
  elif command -v osascript >/dev/null 2>&1; then
    osascript -e 'set png to (the clipboard as «class PNGf»)' \
      -e "set fh to open for access POSIX file \"$f\" with write permission" \
      -e 'write png to fh' -e 'close access fh' >/dev/null 2>&1
  elif command -v wl-paste >/dev/null 2>&1; then wl-paste --type image/png > "$f" 2>/dev/null
  elif command -v xclip >/dev/null 2>&1; then xclip -selection clipboard -t image/png -o > "$f" 2>/dev/null
  fi
  if [ ! -s "$f" ]; then
    echo "No image in the clipboard: copy one (on a Mac, Ctrl+Shift+Cmd+4), or pass files: $(basename "$0") picture.png" >&2
    exit 1
  fi
else
  n=0
  for src in "$@"; do
    [ -f "$src" ] || {{ echo "Not a file: $src" >&2; exit 1; }}
    n=$((n + 1))
    name=$(basename "$src" | sed 's/[^A-Za-z0-9._-]/_/g')  # sed, not tr: GNU tr reads _-\\n as a range
    cp "$src" "$tmp/$stamp-$n-$name" || exit 1
  done
fi
dir=$(ssh -o ConnectTimeout={TIMEOUT} -- {q} {shlex.quote(prep)}) || {{ echo "Could not reach {host}" >&2; exit 1; }}
dir=$(printf '%s\\n' "$dir" | tail -n 1)
scp -q -o ConnectTimeout={TIMEOUT} -- "$tmp"/* {q}:"$dir/" || {{ echo "Copying to {host} failed" >&2; exit 1; }}
paths=""
for f in "$tmp"/*; do paths="$paths${{paths:+ }}$dir/$(basename "$f")"; done
if command -v pbcopy >/dev/null 2>&1; then printf '%s' "$paths" | pbcopy
elif command -v wl-copy >/dev/null 2>&1; then printf '%s' "$paths" | wl-copy
elif command -v xclip >/dev/null 2>&1; then printf '%s' "$paths" | xclip -selection clipboard
fi
echo "$paths"
echo "Copied to {host}; the path is in the clipboard: paste it into Claude Code." >&2
"""


def ssh_hosts():
    """The Host names in ~/.ssh/config and the files it includes, without patterns (* ? !)."""
    out, seen = [], set()

    def read(path, depth):
        if depth > 4 or path in seen:
            return
        seen.add(path)
        try:
            with open(path, errors="replace") as f:
                lines = f.read().splitlines()
        except OSError:
            return
        for line in lines:
            parts = line.strip().split(None, 1)
            if len(parts) < 2 or parts[0].startswith("#"):
                continue
            key, value = parts[0].lower(), parts[1].split("#")[0]
            if key == "include":
                for pat in value.split():
                    pat = os.path.expanduser(pat)
                    pat = pat if os.path.isabs(pat) else os.path.join(HOME, ".ssh", pat)
                    for p in sorted(glob.glob(pat)):
                        read(p, depth + 1)
            elif key == "host":
                for name in value.split():
                    if HOST.fullmatch(name) and name not in out:
                        out.append(name)

    read(os.path.join(HOME, ".ssh", "config"), 0)
    return out


def remotes():
    return [r for r in load_config().get("remotes", []) if isinstance(r, dict)]


def remote(rid):
    r = next((r for r in remotes() if r.get("id") == rid), None)
    if not r:
        raise ApiError(f"Unknown remote machine: {rid}", 404)
    return r


def remotes_state():
    """GET /api/remotes."""
    rows = [dict(r, session=session_name(), launcher=pretty(launcher_path(r["command"])), paste=paste_command(r["command"]),
                 launcher_ok=all(is_our_launcher(launcher_path(c)) for c in (r["command"], paste_command(r["command"]))))
            for r in remotes()]
    return {"remotes": rows, "hosts": ssh_hosts(), "ssh": bool(ssh_binary()), "on_path": launcher_dir_in_path(),
            "launcher_dir": pretty(LAUNCHER_DIR)}


def check_host(host):
    host = (host or "").strip()
    if not HOST.fullmatch(host):
        raise ApiError("Write a host from ~/.ssh/config, or user@host: letters, digits, dots, dashes, _ and @")
    return host


def op_remote_add(label, host, command):
    """A remote machine: its launcher in ~/.local/bin and its entry in config.json."""
    label, command = (label or "").strip(), (command or "").strip()
    if not label:
        raise ApiError("Give the remote machine a name")
    check_label(label)
    host = check_host(host)
    taken = profiles() + remotes()
    err = command_conflict(command, taken) or command_conflict(paste_command(command), taken)
    if err:
        raise ApiError(err)
    rid = re.sub(r"[^a-z0-9]+", "-", command.lower()).strip("-") or "remote"
    ids = {r.get("id") for r in remotes()}
    base, n = rid, 2
    while rid in ids:
        rid, n = f"{base}-{n}", n + 1
    if not ssh_binary():
        raise ApiError("ssh is not installed on this computer")
    bk = Backup("remote-add", f"Remote machine {label} ({host})")
    write_launcher(command, "", label, bk, script=remote_script(host, label))
    write_launcher(paste_command(command), "", label, bk, script=paste_script(host, label))
    bk.copy(CONFIG_FILE, "config.json")
    cfg = load_config()
    cfg.setdefault("remotes", []).append({"id": rid, "label": label, "host": host, "command": command})
    write_json(CONFIG_FILE, cfg)
    msg = (f"Added {label}: run {command} in a terminal to use Claude Code on {host}, "
           f"and {paste_command(command)} to send it the image you copied.")
    if not launcher_dir_in_path():
        msg += f" Note: {pretty(LAUNCHER_DIR)} is not in your PATH yet."
    return {"message": msg, "backup": bk.close(), "id": rid}


def op_remote_delete(rid):
    r = remote(rid)
    bk = Backup("remote-delete", f"Remove remote machine {r['label']}")
    for c in (r["command"], paste_command(r["command"])):
        if is_our_launcher(launcher_path(c)):
            bk.stash(launcher_path(c), f"launcher-{c}")
    bk.copy(CONFIG_FILE, "config.json")
    cfg = load_config()
    cfg["remotes"] = [x for x in cfg.get("remotes", []) if x.get("id") != rid]
    if not cfg["remotes"]:
        cfg.pop("remotes")
    write_json(CONFIG_FILE, cfg)
    return {"message": f"Removed {r['label']}. Nothing changed on {r['host']}.", "backup": bk.close()}


def ensure_remotes():
    """At start: the remote machines' commands follow the current script (after an update, or when this
    computer's name changed). Only ours, only when they differ. Returns (lines, backup)."""
    todo = []
    for r in remotes():
        for command, script in ((r["command"], remote_script(r["host"], r["label"])),
                                (paste_command(r["command"]), paste_script(r["host"], r["label"]))):
            p = launcher_path(command)
            if not is_our_launcher(p):
                continue  # missing or not ours: the Profiles tab says so, never written here
            with open(p, errors="replace") as f:
                if f.read() != script:
                    todo.append((command, script))
    if not todo:
        return [], None
    bk = Backup("remote-update", "Update the remote machines' commands")
    for command, script in todo:
        write_launcher(command, "", "", bk, script=script)
    return [f"updated {', '.join(c for c, _ in todo)}"], bk.close()


def op_remote_open(rid):
    """A terminal window with Claude Code on the remote machine."""
    r = remote(rid)
    script = (f"#!/bin/sh\n# cc-profiles: Claude Code on {r['host']} ({r['label']})\nrm -f \"$0\"\n"
              + ssh_run(r["host"], r["label"]) + 'exec "${SHELL:-/bin/sh}" -l\n')
    return open_script(script, f"remote-{rid}", f"Opening {r['label']} in {{terminal}}: Claude Code on {r['host']}.")


def op_remote_check(rid):
    """Sign in to the remote machine without a prompt and see whether claude and tmux are there."""
    r = remote(rid)
    ssh = ssh_binary()
    if not ssh:
        raise ApiError("ssh is not installed on this computer")
    try:
        p = subprocess.run([ssh, "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", "--", r["host"],
                            remote_command(CHECK)], capture_output=True, text=True, timeout=20,
                           stdin=subprocess.DEVNULL, env=tool_env())
    except subprocess.TimeoutExpired:
        return {"ok": False, "reach": False, "error": f"{r['host']} did not answer in 20 seconds"}
    except OSError as e:
        return {"ok": False, "reach": False, "error": str(e)}
    if p.returncode == 255:  # ssh's own failure: the host, the network or the sign-in
        err = (p.stderr.strip().splitlines() or ["ssh failed"])[-1]
        hint = ("ssh needs a password or a passphrase, which it cannot ask here: copy your key to the remote "
                "machine (ssh-copy-id) and add it to the SSH agent (ssh-add)") if "Permission denied" in err else ""
        return {"ok": False, "reach": False, "error": err, "hint": hint}
    lines = [l.strip() for l in p.stdout.splitlines()]
    if CHECK_DONE not in lines:  # the login shell there failed before the end: never a false "ok"
        err = (p.stderr.strip().splitlines() or [f"exit code {p.returncode}"])[-1]
        return {"ok": False, "reach": True, "error": f"The login shell on {r['host']} could not run the check: {err}"}
    path = lambda name: next((l for l in lines if l.startswith("/") and l.endswith("/" + name)), name)
    claude = None if "claude: missing" in lines else path("claude")  # an alias prints no path: still there
    tmux = None if "tmux: missing" in lines else path("tmux")
    return {"ok": bool(claude), "reach": True, "claude": claude, "tmux": tmux}
