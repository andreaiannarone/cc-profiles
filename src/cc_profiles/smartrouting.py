# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Andrea Iannarone
"""cc-profiles: Smart Routing settings, and what they put in Claude Code's own files."""

import copy
import json
import os
import re
import shlex

from . import localrun, routing
from .core import (CONFIG_FILE, DATA_DIR, ApiError, Backup, folder_missing, load_config, load_settings, pretty, profile,
                   profiles, session_hint, write_json, write_text)
from .settings import effective, save_settings_file, settings_files
from .info import claude_version
from .hooks import add_hook, groups_of, remove_hook
from .agents import build_agent
from .command import command_exe
from .routehook import LOG_DIR, log_files

# ---------------------------------------------------------------------------
# Smart Routing
# ---------------------------------------------------------------------------
# config.json holds "routing": {"global": {…}, "profiles": {id: {…}}}, the shape of
# routing.DEFAULTS; a profile that is not listed follows the global settings. While routing is on
# in a profile, its files hold two things, both marked and both removed when it is off:
#   settings.json   five hooks that run `cc-profiles route-hook` (see routehook.py)
#   agents/         cc-simple.md, cc-standard.md, cc-complex.md
# The hooks read config.json at every call, so a change of mode or rules applies at once, also to
# open sessions; only turning routing on or off, and the agents' model and effort, need a new one.
GLOBAL = "*"  # the scope of the global settings: never a profile's id
HOOK_MARK = "# cc-profiles smart routing"
AGENT_MARK = "# managed by cc-profiles"
HOOK_TIMEOUT = 10
HOOKS = [("SessionStart", ""), ("PreToolUse", "Agent"), ("SubagentStart", ""), ("PostToolUse", "Agent|SubagentHandback"),
         ("SubagentStop", "")]
AGENT_COLORS = {"simple": "green", "standard": "blue", "complex": "purple"}
MODEL_LABELS = {"haiku": "Haiku", "sonnet": "Sonnet", "opus": "Opus", "fable": "Fable"}
CHECKED_VERSION = "2.1.358"  # the Claude Code version routing was tried on
RULES_MAX, WORDS_MAX = 60, 40


# --- configuration -----------------------------------------------------------------
def routing_config(cfg=None):
    r = (cfg or load_config()).get("routing")
    r = r if isinstance(r, dict) else {}
    own = r.get("profiles")
    return {"global": r.get("global") if isinstance(r.get("global"), dict) else {}, "profiles": own if isinstance(own, dict) else {}}


def check_routing(c):
    """The page's settings, checked one by one; raises ApiError with what to fix."""
    if not isinstance(c, dict):
        raise ApiError("Invalid routing settings")
    if c.get("mode") not in routing.MODES:
        raise ApiError("Pick a mode: economy, balanced or performance")
    if not isinstance(c.get("enabled"), bool) or not isinstance(c.get("escalation"), bool) or not isinstance(c.get("local"), bool):
        raise ApiError("Invalid value: expected true or false")
    excluded = c.get("excluded")
    if not isinstance(excluded, list) or any(m not in routing.MODELS for m in excluded):
        raise ApiError("Excluded models: haiku, sonnet, opus or fable")
    if set(excluded) >= set(routing.MODELS[:3]):
        raise ApiError("Leave at least one of Haiku, Sonnet and Opus available")
    n = c.get("max_escalations")
    if type(n) is not int or not 1 <= n <= routing.MAX_ESCALATIONS:
        raise ApiError(f"Escalations: from 1 to {routing.MAX_ESCALATIONS}")
    if c.get("default_model") not in ("auto",) + routing.MODELS:
        raise ApiError("Default model: by difficulty, or one of the models")
    levels = {}
    for level in routing.LEVELS:
        lv = (c.get("levels") or {}).get(level) if isinstance(c.get("levels"), dict) else None
        if not isinstance(lv, dict) or lv.get("model") not in routing.MODELS:
            raise ApiError(f"Pick a model for {level} tasks")
        if lv.get("effort") not in ("",) + routing.EFFORTS:
            raise ApiError(f"Effort of {level} tasks: {', '.join(routing.EFFORTS)}, or the conversation's")
        levels[level] = {"model": lv["model"], "effort": lv["effort"]}
    return {"enabled": c["enabled"], "mode": c["mode"], "default_model": c["default_model"], "levels": levels,
            "escalation": c["escalation"], "local": c["local"], "max_escalations": n, "excluded": [m for m in routing.MODELS if m in excluded],
            "rules": check_rules(c.get("rules"))}


def check_rules(rules):
    if not isinstance(rules, list) or len(rules) > RULES_MAX:
        raise ApiError(f"Rules: a list of up to {RULES_MAX}")
    out, ids = [], set()
    for r in rules:
        if not isinstance(r, dict):
            raise ApiError("Invalid rule")
        name = " ".join(str(r.get("name") or "").split())
        if not name or len(name) > 60:
            raise ApiError("Give the rule a name, up to 60 characters")
        if r.get("target") not in routing.LEVELS + routing.MODELS:
            raise ApiError(f"{name}: pick a difficulty or a model")
        lists = {}
        for key, what in (("words", "word or phrase"), ("agents", "agent")):
            v = r.get(key) or []
            if not isinstance(v, list) or any(not isinstance(x, str) for x in v):
                raise ApiError(f"{name}: expected a list of {what}s")
            v = [" ".join(x.split()) for x in v]
            lists[key] = [x for i, x in enumerate(v) if x.strip("*^ ") and x not in v[:i]]
            if len(lists[key]) > WORDS_MAX or any(len(x) > 80 for x in lists[key]):
                raise ApiError(f"{name}: up to {WORDS_MAX} entries of 80 characters")
        if not lists["words"] and not lists["agents"]:
            raise ApiError(f"{name}: write at least one word or one agent it applies to")
        rid = str(r.get("id") or "") if re.fullmatch(r"[a-z0-9-]{1,40}", str(r.get("id") or "")) else "rule"
        base, i = rid, 2
        while rid in ids:
            rid, i = f"{base}-{i}", i + 1
        ids.add(rid)
        out.append({"id": rid, "name": name, "target": r["target"], "words": lists["words"], "agents": lists["agents"],
                    "enabled": r.get("enabled") is not False})
    return out


# --- Claude Code's files -------------------------------------------------------------
def hook_command():
    """Does nothing, without an error, when cc-profiles is gone or this file reached another computer."""
    exe = command_exe()
    first = exe.split(" ")[0]
    home = "" if DATA_DIR == os.path.expanduser("~/.cc-profiles") else f"CC_PROFILES_HOME={shlex.quote(DATA_DIR)} "
    return f"command -v {first} >/dev/null 2>&1 || exit 0; {home}{exe} route-hook 2>/dev/null || true {HOOK_MARK}"


def our_hooks(data):
    """[(event, matcher, group, hook)] of the hooks cc-profiles wrote in a settings file."""
    return [(event, g.get("matcher") or "", g, h) for event, groups in groups_of(data).items() for g in groups
            if isinstance(g, dict) and isinstance(g.get("hooks"), list)
            for h in g["hooks"] if isinstance(h, dict) and str(h.get("command") or "").endswith(HOOK_MARK)]


def with_hooks(data, on):
    """The settings with exactly our hooks (or none), or None when they are already so."""
    want = [(e, m, {"type": "command", "command": hook_command(), "timeout": HOOK_TIMEOUT}) for e, m in HOOKS] if on else []
    have = our_hooks(data)
    key = lambda e, m, h: json.dumps([e, m, h], sort_keys=True)
    if sorted(key(e, m, h) for e, m, _, h in have) == sorted(key(*w) for w in want):
        return None
    data = copy.deepcopy(data)
    for event, _, g, h in our_hooks(data):
        remove_hook(data, event, g, h)
    for w in want:
        add_hook(data, *w)
    return data


def agent_text(level, cfg):
    description, extra = routing.AGENTS[level]
    lv = cfg["levels"][level]
    text = build_agent({"name": routing.AGENT_PREFIX + level, "description": description,
                        "model": routing.allowed(lv["model"], cfg["excluded"]), "effort": lv["effort"],
                        "color": AGENT_COLORS[level]}, routing.AGENT_PROMPT.format(extra=extra))
    return text.replace("---\n", f"---\n{AGENT_MARK}\n", 1)


def _head(path):
    try:
        with open(path, errors="replace") as f:
            return f.read(20000)
    except OSError:
        return None


def is_our_agent(path):
    return (_head(path) or "").startswith(f"---\n{AGENT_MARK}\n")


def level_agent_paths(prof):
    return {level: os.path.join(prof["dir_abs"], "agents", routing.AGENT_PREFIX + level + ".md") for level in routing.LEVELS}


def file_changes(cfg, off=False):
    """What has to change in the profiles' files for the settings in cfg (config.json):
    ([(profile, new settings)], [(path, text, or None to remove)], problems). A file several
    profiles share counts once, and stays while routing is on in one of them."""
    present = [p for p in profiles() if not folder_missing(p)]
    settings, agents = {}, {}
    for p in present:
        c = routing.effective(cfg, p["id"])
        on = c["enabled"] and not off
        path = settings_files(p)["settings"]
        s = settings.setdefault(os.path.realpath(path), {"prof": p, "on": False, "path": path})
        s["on"] = s["on"] or on
        for level, path in level_agent_paths(p).items():
            a = agents.setdefault(os.path.realpath(path), {"path": path, "text": None})
            if on and a["text"] is None:
                a["text"] = agent_text(level, c)
    writes, files, problems = [], [], []
    for s in settings.values():
        data, err = load_settings(s["path"])
        if err:
            if s["on"]:
                problems.append(f"{pretty(s['path'])} has an error ({err}): fix it in Settings, the advanced editor")
            continue
        new = with_hooks(data, s["on"])
        if new is not None:
            writes.append((s["prof"], new))
    for real, a in agents.items():
        now = _head(real)
        if now is not None and not is_our_agent(real):
            if a["text"]:
                problems.append(f"{pretty(a['path'])} is an agent of yours with a name Smart Routing uses: rename it")
        elif now != a["text"]:
            files.append((real, a["text"]))
    return writes, files, problems


def apply_changes(writes, files, bk):
    for prof, data in writes:
        save_settings_file(prof, "settings", data, bk)
        bk.note(f"{prof['label']}: hooks {'added to' if our_hooks(data) else 'removed from'} settings.json")
    for path, text in files:
        if text is None:
            bk.stash(path, os.path.basename(path))
        else:
            bk.mkdir(os.path.dirname(path))
            bk.copy(path, os.path.basename(path))
            write_text(path, text)
        bk.note(f"{pretty(path)} {'removed' if text is None else 'written'}")


def ensure_routing():
    """At every start of the server: the hooks and the agents match the settings and this version
    of cc-profiles (its path may have changed; a copied or imported profile brings the hooks of the
    other one). Returns (lines to print, backup path or None)."""
    writes, files, _ = file_changes(load_config())
    if not writes and not files:
        return [], None
    bk = Backup("routing", "Update Smart Routing's hooks and agents")
    apply_changes(writes, files, bk)
    return list(bk.log), bk.close()


def sync_routing(bk):
    """Inside another operation's backup, after a profile was added: its hooks and agents too."""
    writes, files, _ = file_changes(load_config())
    apply_changes(writes, files, bk)


def has_traces():
    writes, files, _ = file_changes(load_config(), off=True)
    return bool(writes or files)


def remove_routing(bk):
    """For `cc-profiles uninstall`: every hook and agent out of the profiles, and routing off in
    config.json, so a later start does not write them again. Returns the lines to print."""
    cfg = load_config()
    writes, files, _ = file_changes(cfg, off=True)
    r = routing_config(cfg)
    for c in [r["global"]] + list(r["profiles"].values()):
        if isinstance(c, dict) and c.get("enabled"):
            c["enabled"] = False
    cfg["routing"] = r
    bk.copy(CONFIG_FILE, "config.json")
    write_json(CONFIG_FILE, cfg)
    n = len(bk.log)
    apply_changes(writes, files, bk)
    return bk.log[n:]


# --- operations ----------------------------------------------------------------------
def scope_label(scope):
    return "every profile" if scope == GLOBAL else profile(scope)["label"]


def write_routing(scope, saved, title, message):
    """Save a scope's settings (None: the profile follows the global ones) and bring the profiles'
    files in line, in one backup."""
    cfg = load_config()
    r = routing_config(cfg)
    if scope == GLOBAL:
        r["global"] = saved or {}
    elif saved is None:
        r["profiles"].pop(scope, None)
    else:
        r["profiles"][scope] = saved
    cfg["routing"] = r
    writes, files, problems = file_changes(cfg)
    if problems:
        raise ApiError(problems[0])
    bk = Backup("routing", title)
    bk.copy(CONFIG_FILE, "config.json")
    write_json(CONFIG_FILE, cfg)
    apply_changes(writes, files, bk)
    hint = session_hint(profile(scope)) if scope != GLOBAL and (writes or files) else ""
    return {"message": message + hint, "backup": bk.close()}


def op_routing_save(scope, settings):
    label = scope_label(scope)
    before = scope_settings(scope)
    new = check_routing(settings)
    if new["enabled"] != before["enabled"]:
        message = (f"Smart Routing is {'on' if new['enabled'] else 'off'} in {label}" + (", unless it has settings of its own" if scope == GLOBAL else "")
                   + (": it starts with the next Claude Code session." if new["enabled"] else ": Claude Code picks the models as before."))
    else:
        message = f"Smart Routing settings of {label} saved."
    return write_routing(scope, new, f"Smart Routing of {label}", message)


def op_routing_inherit(pid, inherit):
    """Make a profile follow the global settings, or give it a copy of its own to change."""
    label = profile(pid)["label"]
    if inherit:
        return write_routing(pid, None, f"Smart Routing of {label}: the global settings", f"{label} follows the global Smart Routing settings.")
    return write_routing(pid, scope_settings(GLOBAL), f"Smart Routing of {label}: settings of its own",
                         f"{label} has Smart Routing settings of its own.")


def op_routing_reset(scope):
    """Modes, models, escalation and rules back to the defaults; on or off stays."""
    label = scope_label(scope)
    saved = dict(routing.complete(None), enabled=scope_settings(scope)["enabled"])
    return write_routing(scope, saved, f"Smart Routing defaults of {label}", f"Smart Routing of {label} is back to the default settings.")


def op_routing_clear(pid):
    """Move the history of decisions of a profile (or of all) into a backup."""
    pids = [p["id"] for p in profiles()] if pid == "all" else [profile(pid)["id"]]
    paths = [f for i in pids for f in log_files(i) if os.path.isfile(f)]
    if not paths:
        raise ApiError("There is no routing history to clear")
    bk = Backup("routing-clear", "Clear the Smart Routing history")
    for f in paths:
        bk.stash(f)
    return {"message": "Smart Routing history cleared.", "backup": bk.close()}


def drop_profile(cfg, pid, bk):
    """A deleted profile's settings, out of cfg (config.json), and its history into the backup."""
    for f in log_files(pid):
        bk.stash(f)
    if isinstance(cfg.get("routing"), dict) and isinstance(cfg["routing"].get("profiles"), dict):
        cfg["routing"]["profiles"].pop(pid, None)


# --- state -----------------------------------------------------------------------------
def scope_settings(scope):
    cfg = load_config()
    return routing.complete(routing_config(cfg)["global"]) if scope == GLOBAL else routing.effective(cfg, profile(scope)["id"])


def env_of(prof, key):
    env, _ = effective(prof, "env")
    return str((env if isinstance(env, dict) else {}).get(key) or os.environ.get(key) or "")


def blockers(prof):
    """What in a profile's settings keeps routing from working, though it is on."""
    out = []
    cfg = load_config()
    if routing.effective(cfg, prof["id"])["local"] and not localrun.settings(cfg):
        out.append("Local tasks are on, but no local model is set up: simple tasks go to the agents")
    if effective(prof, "disableAllHooks")[0] is True:
        out.append("Hooks are turned off (disableAllHooks): routing cannot run")
    if env_of(prof, "CLAUDE_CODE_SUBAGENT_MODEL_FORCE").lower() in ("1", "true", "yes", "on"):
        out.append("CLAUDE_CODE_SUBAGENT_MODEL_FORCE puts every subagent on one model: routing has no effect")
    if env_of(prof, "CLAUDE_CODE_EFFORT_LEVEL"):
        out.append("CLAUDE_CODE_EFFORT_LEVEL sets one effort for everything: the levels' effort has no effect")
    models, _ = effective(prof, "availableModels")
    if isinstance(models, list):
        names = [str(m) for m in models]
        cfg = routing.effective(load_config(), prof["id"])
        gone = {lv["model"] for lv in cfg["levels"].values() if not any(lv["model"] in n for n in names)}
        if gone:
            out.append(f"availableModels leaves out {', '.join(sorted(MODEL_LABELS[m] for m in gone))}: Claude Code replaces it")
    for which in ("settings", "local"):
        perms = load_settings(settings_files(prof)[which])[0].get("permissions")
        deny = perms.get("deny") if isinstance(perms, dict) else None
        if isinstance(deny, list) and "Agent" in deny:
            out.append("A deny rule for Agent stops Claude from starting subagents: there is nothing to route")
            break
    return out


def profile_status(prof, cfg, own):
    if folder_missing(prof):
        return {"id": prof["id"], "label": prof["label"], "missing": True, "enabled": False, "own": prof["id"] in own, "installed": False, "problems": []}
    c = routing.effective(cfg, prof["id"])
    data, err = load_settings(settings_files(prof)["settings"])
    installed = not err and with_hooks(data, True) is None and all(os.path.isfile(p) for p in level_agent_paths(prof).values())
    problems = blockers(prof) if c["enabled"] else []
    if c["enabled"] and not installed:
        problems.insert(0, "Its hooks or agents are missing or changed: save the settings, or restart cc-profiles, to write them again")
    return {"id": prof["id"], "label": prof["label"], "enabled": c["enabled"], "mode": c["mode"], "own": prof["id"] in own,
            "installed": installed, "problems": problems, "missing": False}


def version_tuple(v):
    m = re.search(r"(\d+)\.(\d+)\.(\d+)", v or "")
    return tuple(int(x) for x in m.groups()) if m else None


def support(version):
    """What the installed Claude Code lets routing do. min: the first version the documentation names."""
    v = version_tuple(version)
    rows = [("Model of each subagent", True, "", "a hook sets it when Claude starts the agent"),
            ("Effort per difficulty", True, "", "on the cc- agents; a model without effort levels ignores it"),
            ("Report of an agent in auto mode", True, "2.1.271", "read when the agent hands it back"),
            ("Model of the conversation itself", False, "", "a hook cannot change it: pick it with /model, or in Settings"),
            ("Model of a fork", False, "", "a fork always keeps the conversation's model")]
    return [{"name": n, "ok": ok and (not low or v is None or v >= version_tuple(low)), "min": low, "note": note} for n, ok, low, note in rows]


def last_error():
    try:
        with open(os.path.join(LOG_DIR, "error.txt"), errors="replace") as f:
            return f.read(500).strip()
    except OSError:
        return ""


def routing_state(scope):
    cfg = load_config()
    own = routing_config(cfg)["profiles"]
    if scope != GLOBAL:
        scope = profile(scope)["id"]
    version = claude_version()
    return {"scope": scope, "own": scope == GLOBAL or scope in own, "settings": scope_settings(scope), "defaults": routing.complete(None),
            "profiles": [profile_status(p, cfg, own) for p in profiles()],
            "models": [{"id": m, "label": MODEL_LABELS[m]} for m in routing.MODELS], "efforts": list(routing.EFFORTS),
            "levels": list(routing.LEVELS), "thresholds": routing.MODES, "max_escalations": routing.MAX_ESCALATIONS,
            "version": version or "", "checked_version": CHECKED_VERSION, "support": support(version), "error": last_error()}


def routing_try(settings, title, prompt="", kind=""):
    """The decision for a task written in the page, with the settings as they are there (saved or not)."""
    title = str(title or "").strip()
    if not title:
        raise ApiError("Write a task, e.g. Fix the login redirect")
    c = check_routing(settings)
    return routing.decide(c, {"type": str(kind or ""), "description": title[:300], "prompt": str(prompt or "")[:20000], "model": None})
