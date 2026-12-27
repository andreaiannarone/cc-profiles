# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Andrea Iannarone
"""cc-profiles: the Smart Routing engine.

Decides which model a task given to a subagent runs on: the rules, the classifier, the model
selector and the escalation. Pure functions, no files and nothing imported from the package:
Claude Code waits for a decision every time it starts a subagent (routehook.py), and the page
and `cc-profiles route` explain the same decision. No model is asked, so classifying is free.

A decision goes through these steps, always in this order:
  1. match_rule()   the first enabled rule that matches: the agent's type, then the task's
                    title, then the start of its instructions
  2. classify()     points: where the rule (or the kind of agent) puts the task, plus signals
  3. level_for()    points → simple, standard or complex, by the mode's thresholds
  4. select()       the level's model, or the rule's own, without the excluded ones
  5. escalate()     one model up from the last try, when the same task was not completed
"""

import copy
import re

# From the cheapest to the most capable: aliases, which Claude Code resolves to the current
# version of each family. Another provider or a local model would be a new entry here, with an
# adapter that can start it.
MODELS = ("haiku", "sonnet", "opus", "fable")
EFFORTS = ("low", "medium", "high", "xhigh", "max")
LEVELS = ("simple", "standard", "complex")
AGENT_PREFIX = "cc-"  # the agents cc-profiles writes: cc-simple, cc-standard, cc-complex
LEVEL_AGENTS = {AGENT_PREFIX + level: level for level in LEVELS}
# Claude Code's own agents that follow the conversation's model; the others have one of theirs
GENERIC_AGENTS = ("", "general-purpose", "claude", "Explore", "Plan")

# Points a task needs to be standard and complex. A rule or an agent for simple tasks starts at
# 0, standard at 4, complex at 8; a task nothing recognises at 3.
MODES = {"economy": (5, 10), "balanced": (3, 8), "performance": (1, 6)}
BASE = {"simple": 0, "standard": 4, "complex": 8}
UNKNOWN = 3
MAX_ESCALATIONS = 3
PROMPT_START = 400  # characters of the instructions the rules read: further on, words are incidental

DEFAULT_RULES = [
    {"id": "security", "name": "Security review", "target": "complex", "agents": [],
     "words": ["security", "vulnerabilit*", "exploit*", "threat model*", "sicurezza"]},
    {"id": "architecture", "name": "Architecture", "target": "complex", "agents": ["Plan"],
     "words": ["architect*", "system design", "design decision*", "technical design", "architettur*"]},
    {"id": "testing", "name": "Testing", "target": "standard", "agents": [],
     "words": ["write tests", "add tests", "unit test*", "integration test*", "test coverage", "failing test*", "scrivi test"]},
    {"id": "debugging", "name": "Debugging", "target": "standard", "agents": [],
     "words": ["debug*", "bug", "bugs", "fix", "crash*", "regression*", "root cause", "diagnos*", "memory leak*", "correggi"]},
    {"id": "documentation", "name": "Documentation", "target": "simple", "agents": [],
     "words": ["documentation", "readme", "changelog", "docstring*", "^document", "docs", "documentazione"]},
    {"id": "review", "name": "Code review", "target": "standard", "agents": [],
     "words": ["code review", "review"]},
    {"id": "exploration", "name": "File exploration", "target": "simple", "agents": ["Explore"],
     "words": ["^find", "^search", "^locate", "^list", "^explore", "^grep", "where is", "^summarize", "^read", "^cerca", "^trova", "^elenca",
               "^riassumi"]},
    {"id": "frontend", "name": "Frontend development", "target": "standard", "agents": [],
     "words": ["frontend", "front-end", "css", "react", "vue", "svelte", "component*", "ui"]},
    {"id": "backend", "name": "Backend development", "target": "standard", "agents": [],
     "words": ["backend", "back-end", "api", "endpoint*", "database", "server", "query", "queries"]},
]
# The words these rules had in 0.9.6: saving the settings saved them too. An unchanged list gets the new one.
OLD_WORDS = {
    "documentation": ["documentation", "readme", "changelog", "docstring*", "document", "docs", "documentazione"],
    "debugging": ["debug*", "bug", "bugs", "fix", "crash*", "regression*", "correggi"],
    "exploration": ["find", "search", "locate", "list", "explore", "grep", "where is", "summarize", "read", "cerca", "trova", "elenca"],
}
DEFAULTS = {
    "enabled": False, "mode": "balanced", "default_model": "auto",
    "levels": {"simple": {"model": "haiku", "effort": "low"}, "standard": {"model": "sonnet", "effort": "medium"},
               "complex": {"model": "opus", "effort": "high"}},
    "escalation": True, "max_escalations": 2, "excluded": [], "local": False,
    "rules": [dict(r, enabled=True) for r in DEFAULT_RULES],
}


# --- configuration ---------------------------------------------------------------
def effective(config, pid):
    """A profile's routing settings: its own, else the global ones, else the defaults. config is
    cc-profiles' config.json; a value missing or of the wrong type falls back to the default."""
    routing = config.get("routing") if isinstance(config, dict) else None
    routing = routing if isinstance(routing, dict) else {}
    own = (routing.get("profiles") if isinstance(routing.get("profiles"), dict) else {}).get(pid)
    return complete(own if isinstance(own, dict) else routing.get("global"))


def complete(saved):
    out = copy.deepcopy(DEFAULTS)
    for key, value in (saved.items() if isinstance(saved, dict) else ()):
        if key in out and type(value) is type(out[key]):
            out[key] = copy.deepcopy(value)
    for level, default in DEFAULTS["levels"].items():
        got = out["levels"].get(level)
        out["levels"][level] = dict(default, **(got if isinstance(got, dict) else {}))
    out["rules"] = [r for r in out["rules"] if isinstance(r, dict)]
    for r in out["rules"]:
        if r.get("id") in OLD_WORDS and r.get("words") == OLD_WORDS[r["id"]]:
            r["words"] = next(list(d["words"]) for d in DEFAULT_RULES if d["id"] == r["id"])
    if out["mode"] not in MODES:
        out["mode"] = DEFAULTS["mode"]
    return out


# --- rules -----------------------------------------------------------------------
def word_re(word):
    """A rule's word or phrase: whole words, any case; a * at the end matches how it continues, a ^
    at the start only the first words of the text ("Find the config", not "Implement find and replace")."""
    word = word.strip()
    first = word.startswith("^")
    word = word.lstrip("^ ")
    stem = word.endswith("*")
    body = r"\s+".join(re.escape(w) for w in word.rstrip("*").split())
    return re.compile((r"\A\s*" if first else r"(?<!\w)") + body + ("" if stem else r"(?!\w)"), re.I)


def match_rule(rules, task):
    """(rule, why) of the first enabled rule that matches, or (None, ""). The agent's type counts
    before the title, the title before the instructions; inside each, the order of the list. In the
    instructions a rule for simple tasks and a ^ word do not count: "read app.py, then add…" or "see
    the docs" says nothing about how easy the task is, and a model too weak costs more than it saves."""
    on = [r for r in rules if r.get("enabled", True)]
    kind = task.get("type") or ""
    for r in on:
        if kind and kind.lower() in [str(a).lower() for a in r.get("agents") or []]:
            return r, f"the {kind} agent"
    for text, where in ((task.get("description") or "", "title"), ((task.get("prompt") or "")[:PROMPT_START], "instructions")):
        for r in on:
            if where == "instructions" and r.get("target") == "simple":
                continue
            for w in r.get("words") or []:
                if where == "instructions" and str(w).strip().startswith("^"):
                    continue
                if str(w).strip(" *^") and word_re(str(w)).search(text):
                    return r, f"“{str(w).strip()}” in the {where}"
    return None, ""


# --- classifier ------------------------------------------------------------------
def _any(*words):
    return re.compile("|".join(word_re(w).pattern for w in words), re.I)


SIGNALS = [
    (2, "hard to reason about", _any("race condition*", "deadlock*", "concurren*", "intermittent*", "flaky", "root cause", "algorithm*",
                                     "trade-off*", "tradeoff*", "complex", "performance", "optimi*", "memory leak*", "compless*")),
    (2, "touches the architecture", _any("across the codebase", "public api", "backward* compatib*", "breaking change*", "schema",
                                         "migrat*", "redesign", "cross-module", "dependenc*", "refactor*", "monorepo")),
    (2, "risky to get wrong", _any("production", "payment*", "billing", "authenticat*", "authoriz*", "credential*", "encrypt*",
                                   "data loss", "delete data", "personal data", "produzione", "pagament*")),
]
MECHANICAL = _any("typo*", "^rename", "^reformat", "^format", "^lint", "whitespace", "^sort", "^bump", "^copy", "^rinomina")  # title only
READ_ONLY = _any("read-only", "do not modify", "don't modify", "do not edit", "don't edit", "no changes", "sola lettura")
FILE = re.compile(r"(?<![\w./-])(?:[\w.@-]+/)*[\w@-][\w.@-]*\.[A-Za-z][A-Za-z0-9]{0,4}(?![\w/])")


def classify(task, base):
    """(points, [(points, reason)]) for a task that starts from base points."""
    title, prompt = task.get("description") or "", task.get("prompt") or ""
    text = title + "\n" + prompt[:6000]
    found = [(points, why) for points, why, rx in SIGNALS if rx.search(text)]
    if MECHANICAL.search(title):  # not in the instructions: "then run the lint" is no easier task
        found.append((-2, "a mechanical change"))
    if base == UNKNOWN and READ_ONLY.search(prompt):  # a security review only reads too, and is still hard
        found.append((-1, "only reads"))
    files = len(set(FILE.findall(text)))
    if files >= 3:
        found.append((2 if files >= 8 else 1, f"names {files} files"))
    if len(prompt) >= 1500:
        found.append((2 if len(prompt) >= 6000 else 1, "long instructions"))
    return base + sum(p for p, _ in found), found


def level_for(points, mode):
    standard, complex_ = MODES[mode]
    return "complex" if points >= complex_ else "standard" if points >= standard else "simple"


# --- model selector --------------------------------------------------------------
def allowed(model, excluded):
    """The model, or the closest one that is not excluded: a more capable one first."""
    if model not in excluded or model not in MODELS:
        return model
    i = MODELS.index(model)
    for m in MODELS[i + 1:] + MODELS[:i][::-1]:
        if m not in excluded:
            return m
    return model


def decide(cfg, task, last=None):
    """What to do with a task: {action, level, model, points, rule, reasons, escalation}.

    task: {type, description, prompt, model}: model is the one Claude asked for in this call.
    last: the previous decision on the same task in this conversation, with the verdict of its
    agent, or None. action is "route", "keep" (what Claude asked for stays) or "stop" (tried
    enough: reasons says why)."""
    if last and cfg["escalation"]:
        if RETRY.search(task.get("prompt") or "") and last.get("verdict") != "escalate":
            last = dict(last, verdict="escalate", why="its result was not accepted")
        if last.get("verdict") == "escalate":
            return escalate(cfg, last)
    kind, excluded, reasons = task.get("type") or "", cfg["excluded"], []
    rule, why = match_rule(cfg["rules"], task)
    out = {"action": "route", "rule": rule["name"] if rule else "", "escalation": 0, "level": "", "points": None}
    if rule:
        reasons.append(f"rule {rule['name']}: {why}")
    asked = task.get("model")
    if asked and asked not in excluded:
        return dict(out, action="keep", model=asked, reasons=[f"Claude asked for {asked}"])
    if rule and rule.get("target") in MODELS:
        return dict(out, model=allowed(rule["target"], excluded), reasons=reasons)
    if rule and kind not in LEVEL_AGENTS:
        base = BASE.get(rule.get("target"), UNKNOWN)
    elif kind in LEVEL_AGENTS:  # Claude chose how hard the task is when it picked the agent
        base = BASE[LEVEL_AGENTS[kind]]
        reasons = [f"Claude picked {kind}"]
        out["rule"] = ""
    elif cfg["default_model"] in MODELS:
        return dict(out, model=allowed(cfg["default_model"], excluded), reasons=["no rule matches: the default model"])
    else:
        base = UNKNOWN
        reasons.append("no rule matches")
    points, signals = classify(task, base)
    reasons += [f"{why} ({p:+d})" for p, why in signals]
    level = level_for(points, cfg["mode"])
    model = allowed(cfg["levels"][level]["model"], excluded)
    if model != cfg["levels"][level]["model"]:
        reasons.append(f"{cfg['levels'][level]['model']} is excluded")
    return dict(out, level=level, model=model, points=points, reasons=reasons)


# --- escalation ------------------------------------------------------------------
def escalate(cfg, last):
    """One model up from the last try of a task, never past the complex level's model, and at
    most max_escalations times; then "stop"."""
    n = (last.get("escalation") or 0) + 1
    out = {"rule": last.get("rule", ""), "points": last.get("points"), "escalation": n, "level": "complex", "model": last.get("model")}
    if n > cfg["max_escalations"]:
        tries = "try" if n == 1 else "tries"
        return dict(out, action="stop", escalation=n - 1, reasons=[f"not completed after {n} {tries}, the most the settings allow"])
    top = allowed(cfg["levels"]["complex"]["model"], cfg["excluded"])
    if last.get("model") not in MODELS or top not in MODELS:
        ladder = []
    else:
        ladder = [m for m in MODELS[MODELS.index(last["model"]) + 1:MODELS.index(top) + 1] if m not in cfg["excluded"]]
    if not ladder:
        return dict(out, action="stop", escalation=n - 1, reasons=[f"not completed by {last.get('model')}, the strongest model the settings allow"])
    model = ladder[0]
    level = next((lv for lv in LEVELS if allowed(cfg["levels"][lv]["model"], cfg["excluded"]) == model), "complex")
    return dict(out, action="route", level=level, model=model,
                reasons=[f"{last['model']} did not complete it" + (f": {last['why']}" if last.get("why") else "")])


VERDICT = re.compile(r"^[\s*_`>#-]*ROUTE:[\s*_`]*(done|escalate|blocked)\b[\s*_`:.—–-]*(.*)$", re.I | re.M)


RETRY = re.compile(r"^[\s*_`>#-]*ROUTE:[\s*_`]*retry\b", re.I | re.M)


def verdict(report):
    """("done" | "escalate" | "blocked" | "", reason) from the last ROUTE: line of a report."""
    found = VERDICT.findall(report or "")
    return (found[-1][0].lower(), found[-1][1].strip(" *_`")[:200]) if found else ("", "")


# --- what Claude and the agents are told -------------------------------------------
REPORT = ("End your report with one line: `ROUTE: done` when the task is complete and checked; "
          "`ROUTE: escalate - <why>` when it needs a more capable model (it is harder than it looked, or your checks "
          "still fail after two attempts); `ROUTE: blocked - <why>` when only the user can unblock it.")
POLICY = """Smart Routing is on (cc-profiles): each subagent runs on the cheapest model that fits its task.
- Delegate self-contained work whose reading or output you do not need here. Do a task of a few tool calls yourself: starting an agent costs more than it saves.
- Pick the agent by difficulty: cc-simple (search, docs, logs, mechanical edits), cc-standard (features, fixes, tests, refactoring, review), cc-complex (architecture, security, hard bugs). Do not set the model parameter unless the user names a model.
- Give only what the task needs: the goal, the files, how to check it is done. Pass on results you already have instead of having them read again.
- A report ends with ROUTE: done, escalate or blocked. After escalate, start the same task again with the same description, adding what was tried and why it failed: it goes to the next model up. After blocked, ask the user. If a report says done but your own check shows the work is wrong, start it again the same way, with the line `ROUTE: retry` in its instructions."""
LOCAL_POLICY = """
- A local model is on: it costs nothing and is weaker than cc-simple. For a self-contained task that only finds or reads files in this folder (where something is, a list, a summary of a file or a log), run `{cmd} local "<title>"` with Bash in the background, with the instructions on its standard input (a quoted heredoc), instead of starting cc-simple. It cannot edit, run commands or use the web, and it is slow: one task at a time, and never one you are waiting on. Check what its report claims before you build on it. If it could not do the task, give it to cc-simple."""
AGENTS = {
    "simple": ("Simple, well-defined work: finding files, exploring the repository, documentation, log analysis, small or repetitive edits.",
               "Use search tools and commands instead of reading whole files."),
    "standard": ("Everyday development: features, debugging, refactoring, APIs, tests, code review.",
                 "Run the relevant tests or checks before you report."),
    "complex": ("Hard work only: software architecture, security, bugs others could not solve, critical design decisions.",
                "Weigh the alternatives, and say which risks remain."),
}
AGENT_PROMPT = """You complete one task given by another agent, and report back.

- Do exactly the task. {extra}
- Read only what you need, and never the same thing twice. Use the results you were given.
- Stop after two failed attempts at the same thing.
- Report the result, the files changed and how you checked them, in a few lines.

""" + REPORT
