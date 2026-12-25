# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Andrea Iannarone
"""cc-profiles: Smart Routing inside Claude Code (`cc-profiles route-hook`), and `cc-profiles route`.

Claude Code runs `route-hook` with an event's JSON on stdin (the hooks are written by
smartrouting.py). So, like byfolder.py, this module loads neither the server nor core:

  SessionStart   tells Claude, in a few lines, how to give work to the agents
  PreToolUse     Agent: sets the model of the subagent about to start (routing.decide)
  SubagentStart  asks an agent that is not ours to end its report with a ROUTE: line
  PostToolUse    Agent: which agent the call started. SubagentHandback: its report, in auto mode
  SubagentStop   the report's ROUTE: line and the tokens the agent used

A hook never changes the model of the conversation itself: Claude Code does not let it. Nothing
here may stop a session: on any error the hook says nothing and Claude Code goes on as if it
were not there; the error is kept in routing/error.txt, which the page shows.

The log is ~/.cc-profiles/routing/<profile>.jsonl, one JSON object per event: the title of each
task, never its instructions or the report.
"""

import json
import os
import shutil
import sys
import time

from . import routing

DATA_DIR = os.path.expanduser(os.environ.get("CC_PROFILES_HOME", "~/.cc-profiles"))
LOG_DIR = os.path.join(DATA_DIR, "routing")
LOG_MAX = 2 * 1024 * 1024  # then it becomes <profile>.1.jsonl, in place of the one before
REPEAT = 120  # seconds within which the same call again is Claude Code asking twice, not a new task


# --- log --------------------------------------------------------------------------
def log_files(pid):
    """The log of a profile, oldest first."""
    return [os.path.join(LOG_DIR, pid + ".1.jsonl"), os.path.join(LOG_DIR, pid + ".jsonl")]


def append(pid, event):
    old, path = log_files(pid)
    os.makedirs(LOG_DIR, exist_ok=True)
    try:
        if os.path.getsize(path) > LOG_MAX:
            os.replace(path, old)
    except OSError:
        pass
    line = json.dumps(dict(event, t=round(time.time(), 3)), ensure_ascii=False) + "\n"
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    try:
        os.write(fd, line.encode())  # one write: two sessions never mix their lines
    finally:
        os.close(fd)


def read_events(path, session=None):
    out = []
    try:
        with open(path, errors="replace") as f:
            for line in f:
                if session and session not in line:
                    continue
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if isinstance(e, dict) and (not session or e.get("session") == session):
                    out.append(e)
    except OSError:
        pass
    return out


def tasks_of(events):
    """Every decision, with what is known of its agent: {…decision, agent, resolved, verdict, why,
    usage, transcript, seconds}. An agent that ran again keeps its last report."""
    tasks, by_call, stops = [], {}, {}
    for e in events:
        if e.get("ev") == "decision":
            t = dict(e, verdict="", why="", usage={}, agent="")
            if e.get("again"):  # the same task: the call Claude Code refused never started
                old = next((x for x in reversed(tasks) if x.get("session") == e.get("session") and same_title(x["title"], e["title"])), None)
                if old and not old["agent"]:
                    tasks.remove(old)
            tasks.append(t)
            by_call[(e.get("session"), e.get("call"))] = t
        elif e.get("ev") == "start":
            t = by_call.get((e.get("session"), e.get("call")))
            if t:
                t.update(agent=e.get("agent") or "", resolved=e.get("model") or "")
        elif e.get("ev") in ("report", "stop"):
            s = stops.setdefault((e.get("session"), e.get("agent")), {})
            if e.get("verdict"):
                s.update(verdict=e["verdict"], why=e.get("why", ""))
            if e["ev"] == "stop":
                s.update(ended=e.get("t"), usage=e.get("usage") or {}, transcript=e.get("transcript", ""))
    for t in tasks:
        t.update(stops.get((t.get("session"), t["agent"]), {}) if t["agent"] else {})
    return tasks


def tokens(path):
    """{model: [input, output, cache write, cache read]} of an agent's transcript. Claude Code
    writes a reply on several lines with the same id: it counts once."""
    replies = {}
    try:
        with open(path, errors="replace") as f:
            for line in f:
                if '"usage"' not in line:
                    continue
                try:
                    msg = json.loads(line).get("message") or {}
                    u = msg["usage"]
                    got = [int(u.get(k) or 0) for k in ("input_tokens", "output_tokens", "cache_creation_input_tokens",
                                                        "cache_read_input_tokens")]
                except (ValueError, KeyError, TypeError, AttributeError):
                    continue
                key = msg.get("id") or len(replies)
                if key not in replies or got[1] >= replies[key][1][1]:
                    replies[key] = (msg.get("model") or "", got)
    except OSError:
        pass
    out = {}
    for model, got in replies.values():
        if model.startswith("<"):  # <synthetic>: a message Claude Code wrote itself
            continue
        out[model] = [a + b for a, b in zip(out.get(model, [0, 0, 0, 0]), got)]
    return out


# --- profile ----------------------------------------------------------------------
def load_config():
    try:
        with open(os.path.join(DATA_DIR, "config.json")) as f:
            cfg = json.load(f)
        return cfg if isinstance(cfg, dict) else {}
    except (OSError, ValueError):
        return {}


def profile_of(config, data=None):
    """(id, folder) of the profile Claude Code is running with, from CLAUDE_CONFIG_DIR, or None.
    Not from the hook: profiles that share settings.json share it."""
    real = lambda p: os.path.realpath(os.path.expanduser(p))
    here = real(os.environ.get("CLAUDE_CONFIG_DIR") or "~/.claude")
    for p in config.get("profiles") or []:
        if isinstance(p, dict) and p.get("dir") and real(p["dir"]) == here:
            return p.get("id"), here
    return None


def own_model(kind, folder, cwd):
    """Whether an agent is one Smart Routing leaves alone: it sets its own model, or it is not
    Claude Code's nor a file we can read (a plugin's)."""
    if kind in routing.LEVEL_AGENTS:
        return False
    if kind:
        for d in (os.path.join(cwd or "", ".claude"), folder):
            path = os.path.join(d, "agents", kind + ".md")
            if os.path.sep in kind or not os.path.isfile(path):
                continue
            with open(path, errors="replace") as f:
                head = f.read(20000)
            head = head.split("\n---", 1)[0]
            return any(line.startswith("model:") and line[6:].strip() for line in head.splitlines())
    return kind not in routing.GENERIC_AGENTS


# --- events -----------------------------------------------------------------------
def out(event, **fields):
    print(json.dumps({"hookSpecificOutput": dict(fields, hookEventName=event)}, ensure_ascii=False))


def same_title(a, b):
    return " ".join(str(a or "").lower().split()) == " ".join(str(b or "").lower().split())


def before_agent(cfg, pid, folder, data):
    """PreToolUse: decide, log, and answer with the call's input and its new model."""
    call = data.get("tool_input") or {}
    kind = call.get("subagent_type") or ""
    if own_model(kind, folder, data.get("cwd")):
        return
    session, title = data.get("session_id") or "", call.get("description") or ""
    old, path = log_files(pid)
    past = [t for t in tasks_of(read_events(old, session) + read_events(path, session)) 
            if same_title(t.get("title"), title) and t.get("action") != "stop"
            and t.get("model") != "local"]  # a task the local model gave up on starts the ladder from its first step
    last = past[-1] if past else None
    # auto mode refuses a call a hook changed, and Claude sends it again as we changed it
    if last and not last["agent"] and last.get("model") == call.get("model") and time.time() - last.get("t", 0) < REPEAT:
        append(pid, dict({k: last.get(k) for k in DECISION}, ev="decision", session=session, call=data.get("tool_use_id"), again=True))
        return
    d = routing.decide(cfg, {"type": kind, "description": title, "prompt": call.get("prompt") or "", "model": call.get("model")}, last)
    append(pid, dict(d, ev="decision", session=session, call=data.get("tool_use_id"), type=kind, title=title[:200],
                     parent=data.get("model") or "", project=os.path.basename(data.get("cwd") or ""), mode=cfg["mode"]))
    if d["action"] == "stop":
        out("PreToolUse", permissionDecision="deny",
            permissionDecisionReason=f"Smart Routing: {d['reasons'][0]}. Finish it in this conversation, or tell the user what is missing.")
    elif d["action"] == "route":
        new = dict(call, model=d["model"])
        if kind in routing.LEVEL_AGENTS and d["level"]:
            new["subagent_type"] = routing.AGENT_PREFIX + d["level"]  # the effort is in the agent's file
        if new != call:
            out("PreToolUse", updatedInput=new)


DECISION = ("action", "level", "model", "points", "rule", "reasons", "escalation", "type", "title", "parent", "project", "mode")


def handle(data):
    config = load_config()
    found = profile_of(config)
    if not found:
        return
    pid, folder = found
    cfg = routing.effective(config, pid)
    if not cfg["enabled"]:
        return
    event, session = data.get("hook_event_name"), data.get("session_id") or ""
    if event == "SessionStart":
        text = routing.POLICY
        if cfg["local"] and isinstance(config.get("local_model"), dict):
            text += routing.LOCAL_POLICY.format(cmd="cc-profiles" if shutil.which("cc-profiles") else f"{sys.executable} -m cc_profiles")
        out(event, additionalContext=text)
    elif event == "PreToolUse":
        before_agent(cfg, pid, folder, data)
    elif event == "SubagentStart":
        kind = data.get("agent_type") or ""
        if kind and kind not in routing.LEVEL_AGENTS and not own_model(kind, folder, data.get("cwd")):
            out(event, additionalContext=routing.REPORT)
    elif event == "PostToolUse" and data.get("tool_name") == "SubagentHandback":
        said, why = routing.verdict(str((data.get("tool_input") or {}).get("message") or ""))
        if said:
            append(pid, {"ev": "report", "session": session, "agent": data.get("agent_id"), "verdict": said, "why": why})
    elif event == "PostToolUse":
        answer = data.get("tool_response")
        if isinstance(answer, dict) and answer.get("agentId"):
            append(pid, {"ev": "start", "session": session, "call": data.get("tool_use_id"), "agent": answer["agentId"],
                         "model": answer.get("resolvedModel") or ""})
    elif event == "SubagentStop" and data.get("agent_type"):
        path = os.path.expanduser(data.get("agent_transcript_path") or "")
        said, why = routing.verdict(data.get("last_assistant_message") or "")
        append(pid, {"ev": "stop", "session": session, "agent": data.get("agent_id"), "verdict": said, "why": why,
                     "usage": tokens(path), "transcript": path})


def explain(words):
    """`cc-profiles route "<task>"`: the decision for a task in the current profile, as JSON."""
    config = load_config()
    found = profile_of(config)
    cfg = routing.effective(config, found[0] if found else None)
    d = routing.decide(cfg, {"type": "", "description": " ".join(words), "prompt": "", "model": None})
    print(json.dumps(dict(d, enabled=cfg["enabled"], mode=cfg["mode"], profile=found[0] if found else None), indent=2, ensure_ascii=False))


def main(argv):
    if argv[0] == "route":
        if len(argv) < 2 or argv[1] in ("-h", "--help"):
            print("usage: cc-profiles route \"<task>\"\n\nPrints which model Smart Routing would give the task to, and why. Nothing is started.")
            return 0 if len(argv) > 1 else 2
        explain(argv[1:])
        return 0
    try:
        data = json.load(sys.stdin)
        if isinstance(data, dict):
            handle(data)
    except Exception as e:  # never a reason to disturb the session
        try:
            os.makedirs(LOG_DIR, exist_ok=True)
            with open(os.path.join(LOG_DIR, "error.txt"), "w") as f:
                f.write(f"{time.strftime('%Y-%m-%d %H:%M')} {type(e).__name__}: {e}\n")
        except OSError:
            pass
    return 0
