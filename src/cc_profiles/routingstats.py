# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Andrea Iannarone
"""cc-profiles: Smart Routing analytics, from the local log of decisions (read-only)."""

import os
import time

from . import routing
from .core import ApiError, cached_read, profile, profiles
from .usage import DAY_CHOICES, PRICES_CHECKED, _read_usage, price_of, reply_cost
from .routehook import log_files, read_events, tasks_of

# ---------------------------------------------------------------------------
# Analytics
# ---------------------------------------------------------------------------
# Measured: the decisions, the model each agent ran on, the tokens Claude Code recorded for it.
# Said by the agents: whether a task was completed (their ROUTE: line), not a check of the work.
# Estimated: cost at list price, and what routing saved. The baseline is what Claude Code does
# without routing: the agent on the model of the conversation that started it. Its cost is the
# same tokens at that model's price, counted for the last try of each task only (without routing
# there would be one), against what every try really used. Another model would have used more or
# fewer tokens: that is why it stays an estimate.
HISTORY = 50


def replies_of(task):
    """[(model, input, output, cache write 5 min, cache write 1 h, cache read)] of a task's agent:
    from its transcript, reply by reply, or the totals in the log once Claude Code deleted it."""
    path = task.get("transcript") or ""
    if path and os.path.isfile(path):
        return [r[2:] for r in cached_read("usage", path, _read_usage) if not r[2].startswith("<")]
    return [(m, u[0], u[1], u[2], 0, u[3]) for m, u in (task.get("usage") or {}).items() if isinstance(u, list) and len(u) == 4]


def cost_of(replies, model=None):
    """Cost at list price, on another model when given; None when a price is missing."""
    costs = [reply_cost(model or r[0], *r[1:]) for r in replies]
    return None if None in costs else sum(costs)


def share(part, whole):
    return round(part / whole, 4) if whole else None


def routing_stats(pid, days):
    try:
        n_days = int(days)
    except (TypeError, ValueError):
        n_days = 0
    if n_days not in DAY_CHOICES:
        raise ApiError(f"Invalid period: {days}. Pick 7, 14, 30 or 90 days.")
    since = time.time() - n_days * 86400
    tasks = []
    for p in profiles() if pid == "all" else [profile(pid)]:
        # every event is joined first: a decision and its report may be on two sides of the limit
        events = [e for f in log_files(p["id"]) if os.path.isfile(f) for e in cached_read("routing", f, read_events)]
        tasks += [dict(t, profile=p["id"]) for t in tasks_of(events) if (t.get("t") or 0) >= since]
    tasks.sort(key=lambda t: t.get("t") or 0)

    models, tokens = {}, {"input": 0, "output": 0, "cache_write": 0, "cache_read": 0}
    actual = baseline = 0.0
    compared = measured = 0
    rows = []
    later = {}  # (session, title) → escalation of the next try
    for t in reversed(tasks):
        replies = replies_of(t)
        key = (t.get("session"), " ".join(str(t.get("title") or "").lower().split()))
        retried = later.get(key, 0) > (t.get("escalation") or 0)
        later[key] = t.get("escalation") or 0
        used = sum(sum(r[1:]) for r in replies)
        cost, base = cost_of(replies), cost_of(replies, t.get("parent") or "none")
        if replies:
            measured += 1
        for r in replies:
            m = models.setdefault(r[0], {"model": r[0], "family": price_of(r[0])[0], "input": 0, "output": 0, "cache_write": 0,
                                         "cache_read": 0, "tokens": 0, "cost": 0.0, "agents": set()})
            for k, v in (("input", r[1]), ("output", r[2]), ("cache_write", r[3] + r[4]), ("cache_read", r[5])):
                m[k] += v
                tokens[k] += v
                m["tokens"] += v
            c = reply_cost(r[0], *r[1:])
            m["cost"] = None if c is None or m["cost"] is None else m["cost"] + c
            m["agents"].add((t["profile"], t.get("session"), t["agent"]))
        if replies and cost is not None and base is not None:
            compared += 1
            actual += cost
            baseline += 0 if retried else base
        rows.append({"t": t.get("t"), "profile": t["profile"], "project": t.get("project", ""), "title": t.get("title", ""),
                     "type": t.get("type", ""), "action": t.get("action"), "level": t.get("level", ""), "rule": t.get("rule", ""),
                     "points": t.get("points"), "reasons": t.get("reasons") or [], "model": t.get("model") or "", "ran": t.get("resolved") or "",
                     "parent": t.get("parent", ""), "escalation": t.get("escalation") or 0, "verdict": t.get("verdict", ""),
                     "why": t.get("why", ""), "tokens": used if replies else None, "cost": cost})
    started = [r for r in rows if r["action"] != "stop"]
    chosen = {}
    for r in started:
        chosen[r["model"]] = chosen.get(r["model"], 0) + 1
    said = [r for r in started if r["verdict"]]
    done = sum(r["verdict"] == "done" for r in said)
    return {"profile": pid, "days": n_days, "tasks": len(started), "stopped": len(rows) - len(started),
            "escalations": sum(r["escalation"] > 0 for r in started),
            "chosen": [{"model": m, "tasks": n} for m, n in sorted(chosen.items(), key=lambda x: (routing.MODELS + (x[0],)).index(x[0]))],
            "reports": len(said), "done": done, "success": share(done, len(said)),
            "measured": measured, "tokens": tokens,
            "models": sorted((dict(m, agents=len(m["agents"])) for m in models.values()), key=lambda m: -m["tokens"]),
            "savings": {"compared": compared, "cost": round(actual, 4), "baseline": round(baseline, 4),
                        "saved": round(baseline - actual, 4), "share": share(baseline - actual, baseline)},
            "history": rows[:HISTORY], "prices_checked": PRICES_CHECKED}
