# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Andrea Iannarone
"""cc-profiles: remote machines (Claude Code running on another computer, reached with ssh)."""

import glob
import os
import re
import shlex
import subprocess

from .core import (CONFIG_FILE, HOME, LAUNCHER_DIR, LAUNCHER_MARK, ApiError, Backup, check_label, find_tool,
                   load_config, pretty, profiles, tool_env, write_json)
from .launchers import command_conflict, is_our_launcher, launcher_dir_in_path, launcher_path, write_launcher
from .terminal import open_script

# ---------------------------------------------------------------------------
# Remote machines
# ---------------------------------------------------------------------------
# A remote is a command, like a profile's launcher, that signs in to another computer with ssh
# and starts Claude Code there, inside tmux when it is installed: a dropped connection leaves the
# session running, and the next start goes back into it. Claude Code works on that computer's
# files, with its own sign-in: nothing is copied between the two, and cc-profiles keeps only the
# name, the host and the command (the "remotes" key of config.json), plus the launcher in
# ~/.local/bin with LAUNCHER_MARK. The host is a name from ~/.ssh/config or [user@]host: never an
# option for ssh (no leading dash), and always passed after `--`.
HOST = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.@-]{0,120}")
SESSION = "claude"  # the tmux session on the remote computer
# Runs on the remote computer in a login, interactive shell (where ~/.local/bin and the rest of the
# PATH are set: a plain `ssh host cmd` often does not find claude).
REMOTE = (f"if command -v tmux >/dev/null 2>&1; then exec tmux new-session -A -s {SESSION} claude; "
          "else exec claude; fi")
CHECK = "command -v claude || echo 'claude: missing'; command -v tmux || echo 'tmux: missing'"


def ssh_binary():
    return os.environ.get("CC_PROFILES_SSH_BINARY") or find_tool("ssh")  # tests: a fake ssh


def remote_command(inner):
    """What ssh runs on the remote computer: inner, in the user's login shell there."""
    return 'exec "${SHELL:-/bin/sh}" -lic ' + shlex.quote(inner)


def remote_script(host, label):
    return (f"#!/bin/sh\n{LAUNCHER_MARK} (remote: {label}). Safe to delete.\n"
            f"exec ssh -t -- {shlex.quote(host)} {shlex.quote(remote_command(REMOTE))}\n")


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
    rows = [dict(r, launcher=pretty(launcher_path(r["command"])),
                 launcher_ok=is_our_launcher(launcher_path(r["command"]))) for r in remotes()]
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
    err = command_conflict(command, taken)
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
    bk.copy(CONFIG_FILE, "config.json")
    cfg = load_config()
    cfg.setdefault("remotes", []).append({"id": rid, "label": label, "host": host, "command": command})
    write_json(CONFIG_FILE, cfg)
    msg = f"Added {label}: run {command} in a terminal to use Claude Code on {host}."
    if not launcher_dir_in_path():
        msg += f" Note: {pretty(LAUNCHER_DIR)} is not in your PATH yet."
    return {"message": msg, "backup": bk.close(), "id": rid}


def op_remote_delete(rid):
    r = remote(rid)
    bk = Backup("remote-delete", f"Remove remote machine {r['label']}")
    p = launcher_path(r["command"])
    if is_our_launcher(p):
        bk.stash(p, f"launcher-{r['command']}")
    bk.copy(CONFIG_FILE, "config.json")
    cfg = load_config()
    cfg["remotes"] = [x for x in cfg.get("remotes", []) if x.get("id") != rid]
    if not cfg["remotes"]:
        cfg.pop("remotes")
    write_json(CONFIG_FILE, cfg)
    return {"message": f"Removed {r['label']}. Nothing changed on {r['host']}.", "backup": bk.close()}


def op_remote_open(rid):
    """A terminal window with Claude Code on the remote machine."""
    r = remote(rid)
    script = (f"#!/bin/sh\n# cc-profiles: Claude Code on {r['host']} ({r['label']})\nrm -f \"$0\"\n"
              f"ssh -t -- {shlex.quote(r['host'])} {shlex.quote(remote_command(REMOTE))}\n"
              f'exec "${{SHELL:-/bin/sh}}" -l\n')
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
    path = lambda name: next((l for l in lines if l.startswith("/") and l.endswith("/" + name)), name)
    claude = None if "claude: missing" in lines else path("claude")  # an alias prints no path: still there
    tmux = None if "tmux: missing" in lines else path("tmux")
    return {"ok": bool(claude), "reach": True, "claude": claude, "tmux": tmux}
