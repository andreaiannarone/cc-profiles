# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Andrea Iannarone
"""cc-profiles: the local model's settings: its server (Ollama, LM Studio…), the check and the command."""

import os
import shlex
import time
import urllib.error

from . import localrun
from .core import CONFIG_FILE, DATA_DIR, ApiError, Backup, LAUNCHER_DIR, LAUNCHER_MARK, load_config, pretty, profiles, write_json
from .command import command_exe
from .launchers import command_conflict, is_our_launcher, launcher_dir_in_path, launcher_path, write_launcher

# ---------------------------------------------------------------------------
# Local model
# ---------------------------------------------------------------------------
# config.json holds "local_model": {url, model, context, command, harness}: one for this computer, since the
# server is. Whether a profile gives it tasks is in its routing settings ("local"). `command` is a
# launcher that starts a whole session on it, with LAUNCHER_MARK, or "". localrun.py runs both.
# cc-profiles never installs, starts or stops a model server, and never downloads a model.
SERVERS = [("Ollama", "http://127.0.0.1:11434"), ("LM Studio", "http://127.0.0.1:1234")]
COMMAND = "claude-local"
CHECK_TIMEOUT = 180  # the first answer waits for the model to be loaded in memory
CHECK_TOOL = {"name": "read_file", "description": "Read a file", "input_schema": {
    "type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}}


def local_script():
    home = "" if DATA_DIR == os.path.expanduser("~/.cc-profiles") else f"CC_PROFILES_HOME={shlex.quote(DATA_DIR)} "
    return f"#!/bin/sh\n{LAUNCHER_MARK} (local model). Safe to delete.\n{home}exec {command_exe()} local-session \"$@\"\n"


def saved():
    s = load_config().get("local_model")
    return s if isinstance(s, dict) else {}


def local_state():
    """GET /api/local: the settings, and the servers that answer on this computer."""
    s = localrun.settings(load_config())
    urls = dict((url, name) for name, url in SERVERS)
    if s:
        urls.setdefault(s["url"], "Other server")
    servers = []
    for url, name in urls.items():
        models, error = localrun.server_models(url, timeout=1.5)
        servers.append({"name": name, "url": url, "models": models, "error": error})
    command = saved().get("command") or ""
    return {"settings": dict(s, command=command) if s else None, "servers": servers, "context": localrun.CONTEXT_DEFAULT,
            "command": COMMAND, "launcher_ok": not command or is_our_launcher(launcher_path(command)), "on_path": launcher_dir_in_path(),
            "harnesses": [{"id": h, "label": n, "installed": bool(localrun.program(h))} for h, n in localrun.HARNESSES.items()], "folder": pretty(localrun.CLAUDE_DIR)}


def check_local(url, model, context):
    clean = localrun.check_url(url)
    if not clean:
        raise ApiError("The server must be on this computer, e.g. http://127.0.0.1:11434")
    model = str(model or "").strip()
    if not model or len(model) > 200 or model.startswith("-") or any(ord(c) < 33 for c in model):
        raise ApiError("Pick a model of the local server")
    if localrun.CLOUD.search(model):
        raise ApiError(f"{model} runs on Ollama's servers, not on this computer: pick another model")
    if type(context) is not int or not localrun.CONTEXT_MIN <= context <= localrun.CONTEXT_MAX:
        raise ApiError(f"Context: from {localrun.CONTEXT_MIN} to {localrun.CONTEXT_MAX} tokens")
    return clean, model, context


def op_local_save(url, model, context, command, harness="claude"):
    url, model, context = check_local(url, model, context)
    if harness not in localrun.HARNESSES:
        raise ApiError("Pick what runs the tasks: Claude Code, Codex or Qwen Code")
    if harness != "claude" and not localrun.program(harness):
        raise ApiError(f"{localrun.HARNESSES[harness]} is not installed on this computer: install it, or pick Claude Code")
    command, old = str(command or "").strip(), saved().get("command") or ""
    if command and command != old:
        err = command_conflict(command, profiles())
        if err:
            raise ApiError(err)
    bk = Backup("local-model", f"Local model {model}")
    if old and old != command:
        drop_launcher(old, bk)
    if command:
        write_launcher(command, "", "", bk, script=local_script())
    bk.copy(CONFIG_FILE, "config.json")
    cfg = load_config()
    cfg["local_model"] = {"url": url, "model": model, "context": context, "command": command, "harness": harness}
    write_json(CONFIG_FILE, cfg)
    msg = f"Local model: {model}." + (f" Run {command} in a terminal for a whole session on it." if command else "")
    if command and not launcher_dir_in_path():
        msg += f" Note: {pretty(LAUNCHER_DIR)} is not in your PATH yet."
    return {"message": msg, "backup": bk.close()}


def drop_launcher(command, bk):
    if is_our_launcher(launcher_path(command)):
        bk.stash(launcher_path(command), f"launcher-{command}")
        return True
    return False


def forget_local(bk):
    """The settings and the command, out; returns the lines to print."""
    cfg = load_config()
    s = cfg.pop("local_model", None)
    if s is None:
        return []
    lines = []
    if isinstance(s, dict) and s.get("command") and drop_launcher(s["command"], bk):
        lines.append(f"removed {pretty(launcher_path(s['command']))}")
    bk.copy(CONFIG_FILE, "config.json")
    write_json(CONFIG_FILE, cfg)
    return lines


def op_local_remove():
    if not saved():
        raise ApiError("No local model is set up")
    bk = Backup("local-model", "Remove the local model")
    forget_local(bk)
    return {"message": "Local model removed from cc-profiles. The model itself is still on the computer.", "backup": bk.close()}


def ensure_local():
    """At start: the command follows this version of cc-profiles and its place. Only ours, only when it differs."""
    command = saved().get("command") or ""
    path = launcher_path(command) if command else ""
    if not command or not is_our_launcher(path):
        return [], None
    with open(path, errors="replace") as f:
        if f.read() == local_script():
            return [], None
    bk = Backup("local-model", "Update the local model's command")
    write_launcher(command, "", "", bk, script=local_script())
    return [f"updated {command}"], bk.close()


def local_check(url, model, context):
    """One small question to the model: does it answer the way Claude Code asks, does it call tools,
    and how much context does the server really give it (Ollama only: /api/ps)."""
    url, model, context = check_local(url, model, int(context) if str(context).isdigit() else None)
    start = time.time()
    try:
        got = localrun.request(url, "/v1/messages", {
            "model": model, "max_tokens": 2000, "tools": [CHECK_TOOL],
            "messages": [{"role": "user", "content": "Read the file notes.txt with the read_file tool."}]}, timeout=CHECK_TIMEOUT)
        blocks = [b for b in got.get("content") or [] if isinstance(b, dict)]
    except urllib.error.HTTPError as e:
        hint = "it does not speak Anthropic's Messages API, which Claude Code needs: update it" if e.code in (404, 405) else e.read(300).decode("utf-8", "replace")
        return {"ok": False, "error": f"The server answered with error {e.code}: {hint}"}
    except (OSError, ValueError, AttributeError) as e:
        return {"ok": False, "error": f"No answer from {model} at {url}: {getattr(e, 'reason', None) or e}"}
    seconds = round(time.time() - start, 1)
    tools = any(b.get("type") == "tool_use" and b.get("name") == "read_file" for b in blocks)
    real = None
    try:
        for m in localrun.request(url, "/api/ps").get("models") or []:
            if model in (m.get("name"), m.get("model")) and type(m.get("context_length")) is int:
                real = m["context_length"]
    except (OSError, ValueError, AttributeError):
        pass  # not Ollama
    problems = []
    if not tools:
        problems.append("The model answered without using the tool it was asked to use: it cannot read files, so Claude Code will not work well on it")
    if real is not None and real < context:
        problems.append(f"The server gives this model {real} tokens of context, less than the {context} set here: set the same number in "
                        "both places (in Ollama's settings, or OLLAMA_CONTEXT_LENGTH)")
    return {"ok": not problems, "error": "", "seconds": seconds, "tools": tools, "context": real, "problems": problems}
