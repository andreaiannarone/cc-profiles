"""Smart Routing: the engine (rules, classifier, model selector, escalation), the hook Claude Code
runs, the settings and what they put in the profiles' files, and the analytics."""

import json
import os
import subprocess
import sys

import pytest

from cc_profiles import routing
from conftest import ROOT, child_env
from helpers import basic_home, run_cli

ON = dict(routing.complete(None), enabled=True)


def task(title, prompt="", kind="general-purpose", model=None):
    return {"type": kind, "description": title, "prompt": prompt, "model": model}


def model_for(title, prompt="", kind="general-purpose", last=None, **cfg):
    return routing.decide(dict(ON, **cfg), task(title, prompt, kind), last)["model"]


# --- engine -----------------------------------------------------------------------
@pytest.mark.parametrize("title,model", [
    ("Update the README", "haiku"), ("Find where the config is loaded", "haiku"), ("Rename getUser in user.py", "haiku"),
    ("Add tests for the parser", "sonnet"), ("Fix the login redirect", "sonnet"), ("Build the settings component", "sonnet"),
    ("Add an endpoint for orders", "sonnet"), ("Code review of the last commit", "sonnet"), ("Handle the widgets", "sonnet"),
    ("Security review of the login", "opus"), ("Design the architecture of the sync", "opus"),
    ("Fix a race condition in the payment queue", "opus")])
def test_balanced_picks_the_cheapest_suitable_model(title, model):
    assert model_for(title) == model


def test_modes_move_the_thresholds():
    pick = lambda title: [model_for(title, mode=m) for m in ("economy", "balanced", "performance")]
    assert pick("Add tests for the parser") == ["haiku", "sonnet", "sonnet"]
    assert pick("Refactor the parser") == ["sonnet", "sonnet", "sonnet"]
    assert pick("Design the architecture of the sync") == ["sonnet", "opus", "opus"]
    assert pick("Fix the flaky login") == ["sonnet", "sonnet", "opus"]
    assert pick("Update the README") == ["haiku", "haiku", "haiku"]


def test_points_count_files_length_and_read_only():
    points = lambda title, prompt="": routing.classify(task(title, prompt), 3)[0]
    assert points("Handle it") == 3
    assert points("Handle it", "in a.py, src/b.ts and lib/c.go") == 4
    assert points("Handle it", " ".join(f"src/m{i}.py" for i in range(9))) == 5
    assert points("Handle it", "x " * 900) == 4 and points("Handle it", "x " * 4000) == 5
    assert points("Look at it", "Do not modify anything.") == 2


def test_rules_are_matched_in_a_fixed_order():
    rules = [{"name": "One", "words": ["alpha"], "agents": []}, {"name": "Two", "words": ["beta*"], "agents": ["Explore"]},
             {"name": "Off", "words": ["gamma"], "agents": [], "enabled": False}]
    name = lambda **t: (routing.match_rule(rules, t)[0] or {}).get("name")
    assert name(description="alpha and betas") == "One"  # the order of the list
    assert name(type="Explore", description="alpha") == "Two"  # the agent's type first
    assert name(description="betas", prompt="alpha") == "Two"  # the title before the instructions
    assert name(description="ALPHA") == "One" and name(description="alphabet") is None  # whole words, any case
    assert name(description="gamma") is None
    assert name(description="x", prompt="y" * 500 + " alpha") is None  # far into the instructions: incidental
    assert name(description="a (b", prompt="") is None


def test_a_rule_with_a_model_and_the_default_model():
    rules = [{"name": "Mine", "words": ["invoice*"], "agents": [], "target": "opus", "enabled": True}]
    assert model_for("Rename the invoices file", rules=rules, mode="economy") == "opus"  # whatever the points and the mode
    assert model_for("Rename the invoices file", rules=rules, excluded=["opus"]) == "fable"
    assert model_for("Handle the widgets", default_model="haiku") == "haiku"
    assert model_for("Update the README", default_model="opus") == "haiku"  # only when no rule matches


def test_excluded_models_go_to_the_closest_one():
    assert model_for("Update the README", excluded=["haiku"]) == "sonnet"
    assert model_for("Security review", excluded=["opus", "fable"]) == "sonnet"
    d = routing.decide(dict(ON, excluded=["opus"]), task("Handle it", model="opus"))
    assert d["action"] == "route" and d["model"] == "sonnet"


def test_the_model_claude_asked_for_stays():
    d = routing.decide(ON, task("Update the README", model="opus"))
    assert (d["action"], d["model"]) == ("keep", "opus")


def test_our_agents_follow_the_difficulty_claude_chose():
    assert [model_for("Do it", kind=k) for k in routing.LEVEL_AGENTS] == ["haiku", "sonnet", "opus"]
    assert model_for("Do it", kind="cc-complex", mode="economy") == "sonnet"


def test_escalation_goes_one_model_up_and_stops():
    last = {"model": "haiku", "verdict": "escalate", "why": "tests fail", "escalation": 0, "rule": "Documentation"}
    d = routing.decide(ON, task("Update the README"), last)
    assert (d["model"], d["escalation"], d["level"]) == ("sonnet", 1, "standard") and "tests fail" in d["reasons"][0]
    d = routing.decide(ON, task("Update the README"), dict(d, verdict="escalate"))
    assert (d["model"], d["escalation"]) == ("opus", 2)
    d = routing.decide(ON, task("Update the README"), dict(d, verdict="escalate"))
    assert d["action"] == "stop"
    assert routing.decide(dict(ON, max_escalations=1), task("x"), dict(last, model="sonnet", escalation=1))["action"] == "stop"
    # never past the model of complex tasks, never an excluded one
    assert routing.decide(ON, task("x"), dict(last, model="opus"))["action"] == "stop"
    assert model_for("x", last=last, excluded=["sonnet"]) == "opus"
    # only when the task was not completed, and only when escalation is on
    assert model_for("Update the README", last=dict(last, verdict="done")) == "haiku"
    assert model_for("Update the README", last=last, escalation=False) == "haiku"
    # a result Claude's own check refused counts as not completed
    assert model_for("Update the README", "ROUTE: retry\nThe links are broken", last=dict(last, verdict="done")) == "sonnet"


def test_verdict_is_the_last_route_line():
    assert routing.verdict("Done.\nROUTE: done") == ("done", "")
    assert routing.verdict("ROUTE: done\nthen\n**ROUTE: escalate** - the tests still fail") == ("escalate", "the tests still fail")
    assert routing.verdict("I followed ROUTE: done as asked") == ("", "") and routing.verdict(None) == ("", "")


def test_settings_fall_back_to_the_global_ones_then_the_defaults():
    cfg = {"routing": {"global": {"enabled": True, "mode": "economy"}, "profiles": {"work": {"mode": "performance"}}}}
    assert routing.effective(cfg, "default")["mode"] == "economy" and routing.effective(cfg, "default")["enabled"]
    assert routing.effective(cfg, "work")["mode"] == "performance" and not routing.effective(cfg, "work")["enabled"]
    broken = {"routing": {"global": {"mode": "fast", "levels": {"simple": "x"}, "excluded": "haiku", "rules": ["x"]}}}
    assert routing.effective(broken, "x") == dict(routing.complete(None), rules=[])
    assert routing.effective({"routing": []}, "x") == routing.effective({}, "x") == routing.complete(None)


@pytest.mark.parametrize("title, prompt, kind, model", [
    ("Implement search feature", "", "", "sonnet"), ("Refactor list view", "", "", "sonnet"), ("Fix crash in document parser", "", "", "sonnet"),
    ("Implement copy to clipboard button", "", "", "sonnet"), ("Implement read-only mode", "", "", "sonnet"),
    ("Find root cause of memory leak", "", "", "sonnet"),
    ("Find where config is loaded", "", "", "haiku"), ("Rename variable in utils", "", "", "haiku"), ("Update the README", "", "", "haiku"),
    ("Add pagination", "Read src/users.ts, then add it. See the docs.", "general-purpose", "sonnet"),
    ("Add export endpoint", "Same output format as before. Then run the tests and lint.", "cc-standard", "sonnet"),
    ("Audit token handling", "Do not modify files.", "cc-complex", "opus"),
    ("Security review of login", "Read-only: do not edit anything.", "general-purpose", "opus")])
def test_a_passing_word_does_not_make_a_task_easy(title, prompt, kind, model):
    assert model_for(title, prompt, kind) == model


def test_saved_rules_nobody_changed_get_the_new_words():
    old = [{"id": i, "name": i, "words": w, "agents": [], "target": "simple", "enabled": False} for i, w in routing.OLD_WORDS.items()]
    new = {r["id"]: r["words"] for r in routing.DEFAULT_RULES}
    got = routing.complete({"rules": old + [dict(old[0], words=["document"])]})["rules"]
    assert [r["words"] for r in got] == [new[r["id"]] for r in old] + [["document"]] and not any(r["enabled"] for r in got)


# --- hook --------------------------------------------------------------------------
class Session:
    """Claude Code's side: runs the hook as its settings.json says, with a session's events."""
    def __init__(self, home, profile=""):
        self.home, self.dir, self.calls = home, ".claude" + (f"-{profile}" if profile else ""), 0

    def hook(self, event, **data):
        env = child_env(dict(os.environ, HOME=str(self.home.root), PYTHONPATH=str(ROOT / "src")))
        env.pop("CLAUDE_CONFIG_DIR", None)
        if self.dir != ".claude":
            env["CLAUDE_CONFIG_DIR"] = str(self.home.path(self.dir))
        data = dict({"hook_event_name": event, "session_id": "s1", "cwd": str(self.home.root), "model": "claude-opus-5-6"}, **data)
        r = subprocess.run([sys.executable, "-m", "cc_profiles", "route-hook"], input=json.dumps(data), env=env,
                           capture_output=True, text=True)
        assert r.returncode == 0 and r.stderr == ""
        return json.loads(r.stdout)["hookSpecificOutput"] if r.stdout else None

    def agent(self, title, kind="general-purpose", report="ROUTE: done", usage=(1000, 100, 0, 0), prompt="Do it", **call):
        """One Agent call from start to end; returns the input it ran with, or the refusal."""
        self.calls += 1
        call = dict({"description": title, "prompt": prompt, "subagent_type": kind}, **call)
        out = self.hook("PreToolUse", tool_name="Agent", tool_use_id=f"call{self.calls}", tool_input=call) or {}
        if out.get("permissionDecision") == "deny":
            return out["permissionDecisionReason"]
        call = out.get("updatedInput", call)
        model = {"haiku": "claude-haiku-5-5", "sonnet": "claude-sonnet-5-6"}.get(call.get("model"), "claude-opus-5-6")
        path = self.home.write(f"{self.dir}/projects/p/s1/subagents/agent-a{self.calls}.jsonl", json.dumps(
            {"type": "assistant", "timestamp": "2026-01-01T00:00:00Z", "message": {"id": "m1", "model": model, "usage": dict(zip(
                ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"), usage))}}) + "\n")
        self.hook("SubagentStop", agent_id=f"a{self.calls}", agent_type=kind, last_assistant_message=report,
                  agent_transcript_path=str(path or self.home.path(f"{self.dir}/projects/p/s1/subagents/agent-a{self.calls}.jsonl")))
        self.hook("PostToolUse", tool_name="Agent", tool_use_id=f"call{self.calls}", tool_input=call,
                  tool_response={"status": "completed", "agentId": f"a{self.calls}", "resolvedModel": model})
        return call


def save(app, scope="*", **changes):
    s = app.get(f"/api/routing?scope={scope}")["settings"]
    return app.post("/api/routing/save", {"scope": scope, "settings": dict(s, **changes)})


def test_the_hook_routes_escalates_and_logs(home, app_factory):
    basic_home(home)
    app = app_factory()
    s = Session(home)
    assert s.hook("SessionStart", source="startup") is None  # off: nothing, and no log
    assert "model" not in s.agent("Update the README") and not home.path(".cc-profiles/routing").exists()

    save(app, enabled=True)
    assert "Smart Routing is on" in s.hook("SessionStart", source="startup")["additionalContext"]
    call = s.agent("Update the README", report="ROUTE: escalate - links are generated", run_in_background=True)
    assert call == {"description": "Update the README", "prompt": "Do it", "subagent_type": "general-purpose",
                    "run_in_background": True, "model": "haiku"}  # every other field as it was
    assert s.agent("update the  readme", report="ROUTE: done")["model"] == "sonnet"
    assert s.agent("Update the README", prompt="ROUTE: retry\nstill wrong", report="ROUTE: escalate")["model"] == "opus"
    refused = s.agent("Update the README")
    assert "Smart Routing: not completed" in refused
    assert refused == s.agent("Update the README")  # asking again does not start it over
    assert s.agent("Fix the login", kind="cc-simple")["subagent_type"] == "cc-simple"
    assert s.agent("Handle it", kind="cc-complex", model=None)["model"] == "opus"
    assert s.agent("Handle it now", model="opus")["model"] == "opus"

    st = app.get("/api/routing/stats?profile=default&days=30")
    assert (st["tasks"], st["stopped"], st["escalations"], st["reports"], st["done"]) == (6, 2, 2, 6, 4)
    assert {c["model"]: c["tasks"] for c in st["chosen"]} == {"haiku": 2, "sonnet": 1, "opus": 3}
    assert st["tokens"] == {"input": 6000, "output": 600, "cache_write": 0, "cache_read": 0} and st["measured"] == 6
    # the README took three tries: without routing one, on the conversation's Opus, with the last one's tokens
    one = lambda i, o: (1000 * i + 100 * o) / 1e6
    haiku, sonnet, opus = one(.1, .5), one(2, 10), one(4, 20)
    assert st["savings"]["cost"] == round(2 * haiku + sonnet + 3 * opus, 4)
    assert st["savings"]["baseline"] == round(4 * opus, 4)
    top = st["history"][-1]
    assert (top["title"], top["ran"], top["verdict"], top["why"]) == ("Update the README", "claude-haiku-5-5", "escalate", "links are generated")
    log = home.path(".cc-profiles/routing/default.jsonl").read_text()
    assert "Do it" not in log and "still wrong" not in log  # titles only, never the instructions

    app.post("/api/routing/clear", {"scope": "default"})
    assert app.get("/api/routing/stats?profile=all&days=7")["tasks"] == 0
    assert "no routing history" in app.post_error("/api/routing/clear", {"scope": "default"})


def test_the_hook_leaves_other_agents_and_profiles_alone(home, app_factory):
    basic_home(home)
    home.write(".claude/agents/mine.md", "---\nname: mine\ndescription: x\nmodel: opus\n---\nmodel: in the text\n")
    home.write(".claude/agents/plain.md", "---\nname: plain\ndescription: x\n---\nmodel: in the text\n")
    app = app_factory()
    save(app, "default", enabled=True)
    s = Session(home)
    assert "model" not in s.agent("Update the README", kind="mine")  # its own model
    assert s.agent("Update the README", kind="plain")["model"] == "haiku"
    for kind in ("statusline-setup", "fork", "some-plugin:helper", "../../etc/x"):
        assert "model" not in s.agent("Update the README", kind=kind)
    assert "ROUTE: done" in s.hook("SubagentStart", agent_type="Explore", agent_id="z")["additionalContext"]
    assert s.hook("SubagentStart", agent_type="cc-simple", agent_id="z") is None  # in its instructions already
    assert s.hook("SubagentStart", agent_type="mine", agent_id="z") is None
    assert "model" not in Session(home, "work").agent("Update the README")  # off in Work


def test_a_call_auto_mode_sends_again_is_one_task(home, app_factory):
    basic_home(home)
    app = app_factory()
    save(app, enabled=True)
    s = Session(home)
    call = {"description": "Update the README", "prompt": "x", "subagent_type": "Explore"}
    changed = s.hook("PreToolUse", tool_name="Agent", tool_use_id="c1", tool_input=call)["updatedInput"]
    assert s.hook("PreToolUse", tool_name="Agent", tool_use_id="c2", tool_input=changed) is None
    s.hook("PostToolUse", tool_name="Agent", tool_use_id="c2", tool_response={"status": "async_launched", "agentId": "b", "resolvedModel": "m"})
    s.hook("PostToolUse", tool_name="SubagentHandback", agent_id="b", tool_input={"message": "All good.\nROUTE: done"})
    s.hook("SubagentStop", agent_id="b", agent_type="Explore", last_assistant_message="Handed back.", agent_transcript_path="/nope")
    st = app.get("/api/routing/stats?profile=default&days=7")
    assert (st["tasks"], st["done"], st["history"][0]["model"], st["measured"]) == (1, 1, "haiku", 0)


def test_the_hook_never_stops_a_session(home):
    basic_home(home)
    s = Session(home)
    assert s.hook("PreToolUse") is None  # no config.json yet
    home.json(".cc-profiles/config.json", {"profiles": [{"id": "default", "label": "Default", "dir": "~/.claude"}],
                                           "routing": {"global": {"enabled": True}}})
    assert s.hook("PreToolUse", tool_name="Agent", tool_input="not an object") is None
    assert "AttributeError" in home.path(".cc-profiles/routing/error.txt").read_text()
    home.write(".cc-profiles/config.json", "{broken")
    assert s.hook("PreToolUse", tool_name="Agent", tool_input={}) is None


# --- settings ------------------------------------------------------------------------
def our_files(home, folder):
    settings = home.path(f"{folder}/settings.json")
    data = json.loads(settings.read_text()) if settings.exists() else {}
    hooks = [h for groups in data.get("hooks", {}).values() for g in groups for h in g["hooks"] if "route-hook" in h["command"]]
    return len(hooks), len(list(home.path(folder).glob("agents/cc-*.md")))


def test_turning_routing_on_and_off_keeps_the_users_files(home, app_factory):
    basic_home(home)
    mine = {"PreToolUse": [{"matcher": "Agent", "hooks": [{"type": "command", "command": "echo mine"}]}]}
    home.json(".claude/settings.json", {"model": "opus", "hooks": mine})
    before = home.snapshot()
    app = app_factory()

    r = save(app, enabled=True, levels={"simple": {"model": "haiku", "effort": ""}, "standard": {"model": "sonnet", "effort": "high"},
                                        "complex": {"model": "opus", "effort": "max"}})
    assert "on in every profile" in r["message"] and our_files(home, ".claude") == our_files(home, ".claude-work") == (5, 3)
    data = json.loads(home.path(".claude/settings.json").read_text())
    assert data["model"] == "opus" and data["hooks"]["PreToolUse"][0]["hooks"][0] == mine["PreToolUse"][0]["hooks"][0]
    text = home.path(".claude/agents/cc-standard.md").read_text()
    assert "\nmodel: sonnet\neffort: high\n" in text and "effort" not in home.path(".claude/agents/cc-simple.md").read_text()
    agents = app.get("/api/agents?profile=default")["agents"]
    assert {a["name"] for a in agents if a["valid"]} >= {"cc-simple", "cc-standard", "cc-complex"}
    st = app.get("/api/routing?scope=default")
    assert not st["own"] and all(p["installed"] and not p["problems"] for p in st["profiles"])

    # Work with settings of its own, off: the global ones no longer reach it
    app.post("/api/routing/inherit", {"scope": "work", "inherit": False})
    save(app, "work", enabled=False)
    assert our_files(home, ".claude-work") == (0, 0) and our_files(home, ".claude") == (5, 3)
    app.post("/api/routing/inherit", {"scope": "work", "inherit": True})
    assert our_files(home, ".claude-work") == (5, 3)

    save(app, mode="economy", excluded=["opus"])
    assert "\nmodel: fable\n" in home.path(".claude/agents/cc-complex.md").read_text()
    app.post("/api/routing/reset", {"scope": "*"})
    s = app.get("/api/routing?scope=*")["settings"]
    assert s == dict(routing.complete(None), enabled=True)  # the defaults, still on

    save(app, enabled=False)
    assert our_files(home, ".claude") == our_files(home, ".claude-work") == (0, 0)
    assert json.loads(home.path(".claude/settings.json").read_text())["hooks"] == mine
    app.restore_all()
    assert home.snapshot() == before


def test_routing_settings_survive_a_restart_and_shared_files(home, app_factory):
    basic_home(home)
    os.remove(home.path(".claude-work/settings.json")) if home.path(".claude-work/settings.json").exists() else None
    home.path(".claude-work/settings.json").symlink_to("../.claude/settings.json")
    app = app_factory()
    save(app, "work", enabled=True, mode="performance")
    # the shared file has the hooks; in Default they say nothing, since routing is off there
    assert our_files(home, ".claude")[0] == 5
    assert "model" not in Session(home).agent("Handle it") and Session(home, "work").agent("Handle it")["model"] == "sonnet"
    text = home.path(".claude/settings.json").read_text()
    home.path(".claude/settings.json").write_text(text.replace("route-hook", "route-hook --old", 1))
    app.stop()
    app = app_factory()  # an older command, as after an update: written again at start
    assert "--old" not in home.path(".claude/settings.json").read_text() and our_files(home, ".claude")[0] == 5
    st = app.get("/api/routing?scope=work")
    assert st["own"] and st["settings"]["mode"] == "performance"
    app.post("/api/profiles/delete", {"id": "work", "force": True})
    assert "work" not in json.loads(home.path(".cc-profiles/config.json").read_text())["routing"]["profiles"]


def test_what_keeps_routing_from_working_is_said(home, app_factory):
    basic_home(home)
    home.write(".claude/agents/cc-simple.md", "---\nname: cc-simple\ndescription: my own\n---\n")
    home.json(".claude-work/settings.json", {"disableAllHooks": True, "env": {"CLAUDE_CODE_SUBAGENT_MODEL_FORCE": "1"},
                                             "availableModels": ["sonnet", "opus"], "permissions": {"deny": ["Agent"]}})
    before = home.snapshot()
    app = app_factory()
    s = dict(app.get("/api/routing?scope=*")["settings"], enabled=True)
    assert "an agent of yours" in app.post_error("/api/routing/save", {"scope": "*", "settings": s})
    assert home.snapshot() == before
    save(app, "work", enabled=True)
    problems = " ".join(next(p for p in app.get("/api/routing?scope=work")["profiles"] if p["id"] == "work")["problems"])
    for text in ("disableAllHooks", "MODEL_FORCE", "Haiku", "deny rule for Agent"):
        assert text in problems
    home.write(".claude-work/settings.json", "{broken")
    assert "has an error" in app.post_error("/api/routing/save", {"scope": "work", "settings": s})


def test_wrong_routing_settings_are_refused(home, app_factory):
    basic_home(home)
    app = app_factory()
    good = app.get("/api/routing?scope=*")["settings"]
    rule = {"name": "R", "target": "opus", "words": ["x"], "agents": []}
    for change in ({"mode": "fast"}, {"enabled": 1}, {"excluded": ["haiku", "sonnet", "opus"]}, {"excluded": ["gpt"]},
                   {"max_escalations": 0}, {"max_escalations": True}, {"default_model": "claude-opus-4"}, {"levels": {}},
                   {"levels": dict(good["levels"], simple={"model": "haiku", "effort": "huge"})}, {"rules": "x"},
                   {"rules": [dict(rule, name=" ")]}, {"rules": [dict(rule, words=["*"])]}, {"rules": [dict(rule, target="gpt")]}):
        assert app.post_error("/api/routing/save", {"scope": "*", "settings": dict(good, **change)})
    app.post_error("/api/routing/save", {"scope": "nope", "settings": good})
    app.post("/api/routing/save", {"scope": "*", "settings": dict(good, rules=[rule, dict(rule, words=[" two  words ", "two words"])])})
    rules = app.get("/api/routing?scope=default")["settings"]["rules"]
    assert [r["id"] for r in rules] == ["rule", "rule-2"] and rules[1]["words"] == ["two words"] and rules[0]["enabled"]
    d = app.post("/api/routing/try", {"settings": dict(good, enabled=False), "task": "Security review"})
    assert d["model"] == "opus" and d["reasons"][0].startswith("rule Security review")
    assert "Write a task" in app.post_error("/api/routing/try", {"settings": good, "task": " "})


def test_route_command_and_new_profile_and_uninstall(home, app_factory):
    basic_home(home)
    app = app_factory()
    save(app, enabled=True)
    r = run_cli(home, "route", "Security review of the login")
    assert json.loads(r.stdout)["model"] == "opus" and json.loads(r.stdout)["profile"] == "default"
    app.post("/api/profiles/create", {"label": "Lab", "id": "lab", "command": "claude-lab", "base": "", "share": []})
    assert our_files(home, ".claude-lab") == (5, 3)
    app.stop()
    run_cli(home, "uninstall", "--yes", CC_PROFILES_INSTALL_KIND="source")
    assert our_files(home, ".claude") == our_files(home, ".claude-lab") == (0, 0)
    assert not json.loads(home.path(".cc-profiles/config.json").read_text())["routing"]["global"]["enabled"]
