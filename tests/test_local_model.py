"""A model on this computer: `cc-profiles local` and `local-session` with a fake Claude Code and a
fake model server, its settings and its command."""

import http.server
import json
import os
import subprocess
import sys
import threading

import pytest

from cc_profiles import localrun
from conftest import ROOT, child_env
from helpers import basic_home, run_cli
from test_routing import Session, save

FAKE_CLAUDE = """#!/usr/bin/env python3
import json, os, sys
piped = "-p" in sys.argv
json.dump({"argv": sys.argv[1:], "env": dict(os.environ), "cwd": os.getcwd(), "stdin": sys.stdin.read() if piped else ""},
          open(os.path.join(os.environ["HOME"], "ran.json"), "w"))
mode = os.environ.get("FAKE_MODE", "")
if mode == "slow":
    import time; time.sleep(30)
if mode == "crash":
    sys.exit("it broke")
print(json.dumps({"is_error": mode == "error", "result": {"": "Found it in a.py:1\\nROUTE: done", "escalate": "No.\\nROUTE: escalate - too hard",
      "silent": "Found it", "error": "API error"}[mode],
      "modelUsage": {"tiny:1b": {"inputTokens": 900, "outputTokens": 50, "cacheReadInputTokens": 0, "cacheCreationInputTokens": 0}}}))
"""


FAKE_CODEX = """#!/usr/bin/env python3
import json, os, sys
json.dump({"argv": sys.argv[1:], "env": dict(os.environ), "stdin": sys.stdin.read()}, open(os.path.join(os.environ["HOME"], "ran.json"), "w"))
mode = os.environ.get("FAKE_MODE", "")
say = lambda **e: print(json.dumps(e))
say(type="thread.started")
if mode == "failed":
    say(type="turn.failed", error={"message": "model overloaded"})
    sys.exit(1)
if mode == "garbage":
    print("not json")
say(type="item.completed", item={"type": "error", "message": "Model metadata not found"})
say(type="item.completed", item={"type": "agent_message", "text": "Looking"})
say(type="item.completed", item={"type": "agent_message", "text": "Found it in a.py:1\\nROUTE: done"})
say(type="turn.completed", usage={"input_tokens": 1000, "cached_input_tokens": 600, "output_tokens": 50})
"""


FAKE_QWEN = """#!/usr/bin/env python3
import json, os, sys
settings = json.load(open(os.environ["QWEN_CODE_SYSTEM_SETTINGS_PATH"]))
json.dump({"argv": sys.argv[1:], "env": dict(os.environ), "settings": settings}, open(os.path.join(os.environ["HOME"], "ran.json"), "w"))
bad = os.environ.get("FAKE_MODE") == "failed"
print("[]" if os.environ.get("FAKE_MODE") == "empty" else json.dumps([{"type": "system"}, {"type": "result", "is_error": bad,
      "error": {"message": "model overloaded"} if bad else None, "result": None if bad else "Found it in a.py:1\\nROUTE: done",
      "usage": {"input_tokens": 1000, "output_tokens": 50, "cache_read_input_tokens": 600}}]))
"""


class Server:
    """What Ollama answers, as far as cc-profiles asks."""
    def __init__(self, models=("tiny:1b", "big:cloud"), tools=True, context=65536):
        outer = self
        self.models, self.tools, self.context, self.seen = list(models), tools, context, []

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def answer(self, data, code=200):
                body = json.dumps(data).encode()
                self.send_response(code)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if self.path == "/v1/models":
                    return self.answer({"data": [{"id": m} for m in outer.models]})
                self.answer({"models": [{"name": "tiny:1b", "context_length": outer.context}]})

            def do_POST(self):
                outer.seen.append((self.headers.get("Authorization"), json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
                self.answer({"content": [{"type": "tool_use", "name": "read_file", "input": {}}] if outer.tools else [{"type": "text", "text": "ok"}]})

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.httpd.server_port}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()


@pytest.fixture
def server():
    s = Server()
    yield s
    s.httpd.shutdown()
    s.httpd.server_close()


def setup(app, server, local=True, **changes):
    r = app.post("/api/local/save", dict({"url": server.url, "model": "tiny:1b", "context": 65536, "command": "claude-local"}, **changes))
    save(app, enabled=True, local=local)
    return r


def fake_claude(home):
    home.write(".local/bin/claude", FAKE_CLAUDE)
    os.chmod(home.path(".local/bin/claude"), 0o755)


def run_local(home, *args, stdin="", **env):
    env = child_env(dict(os.environ, HOME=str(home.root), PYTHONPATH=str(ROOT / "src"), PATH=f"{home.path('.local/bin')}:{os.environ['PATH']}", **env))
    env.pop("CLAUDE_CONFIG_DIR", None)
    return subprocess.run([sys.executable, "-m", "cc_profiles", *args], input=stdin, env=env, cwd=str(home.root), capture_output=True, text=True)


def ran(home):
    return json.loads(home.path("ran.json").read_text())


@pytest.mark.parametrize("url,ok", [
    ("http://127.0.0.1:11434", True), ("http://localhost:1234/", True), ("http://[::1]:8080", True), ("http://127.0.0.1", True),
    ("https://ollama.com", False), ("http://192.168.1.5:11434", False), ("http://127.0.0.1.evil.com", False),
    ("http://127.0.0.1:1@evil.com", False), ("http://localhost:1/x", False), ("", False), (None, False)])
def test_only_a_server_on_this_computer(url, ok):
    assert bool(localrun.check_url(url)) == ok


def test_a_task_runs_read_only_and_never_with_the_login(home, app_factory, server):
    basic_home(home)
    fake_claude(home)
    app = app_factory()
    setup(app, server)
    secret = {"ANTHROPIC_API_KEY": "sk-real", "CLAUDE_CODE_OAUTH_TOKEN": "real", "ANTHROPIC_CUSTOM_HEADERS": "x: real",
              "CLAUDE_CODE_USE_BEDROCK": "1", "HTTPS_PROXY": "http://proxy", "CLAUDE_CODE_SESSION_ID": "s1"}
    r = run_local(home, "local", "Find it", stdin="Look in a.py", **secret)
    assert r.returncode == 0 and "Found it in a.py:1" in r.stdout and "cc-simple" not in r.stdout
    got = ran(home)
    env, argv = got["env"], got["argv"]
    assert env["ANTHROPIC_BASE_URL"] == server.url and env["ANTHROPIC_AUTH_TOKEN"] == "local" and env["ANTHROPIC_API_KEY"] == ""
    assert not {"CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_CUSTOM_HEADERS", "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_SESSION_ID"} & set(env)
    assert "127.0.0.1" in env["NO_PROXY"] and env["CLAUDE_CONFIG_DIR"] == str(home.path(".cc-profiles/local-claude"))
    assert "--restricted" in argv and argv[argv.index("--tools") + 1] == "Read,Grep,Glob" and argv[argv.index("--permission-mode") + 1] == "dontAsk"
    assert got["stdin"].startswith("Find it\n\nLook in a.py\n\n") and "ROUTE: done" in got["stdin"]
    log = home.path(".cc-profiles/routing/default.jsonl").read_text()
    assert "Look in" not in log and "Found it" not in log

    d = app.get("/api/routing/stats?profile=default&days=30")
    row = d["history"][0]
    assert (row["model"], row["ran"], row["verdict"], row["tokens"], row["cost"]) == ("local", "tiny:1b", "done", 950, None)
    assert d["chosen"] == [{"model": "local", "tasks": 1}] and d["savings"]["compared"] == 0  # no price, so no saving is claimed

    # given up here, the same task starts the ladder of agents from its first step
    r = run_local(home, "local", "Find the thing", FAKE_MODE="escalate", **secret)
    assert "cc-simple instead" in r.stdout
    assert Session(home).agent("Find the thing")["model"] == "haiku"


def test_a_task_in_codex(home, app_factory, server):
    basic_home(home)
    app = app_factory()
    good = {"url": server.url, "model": "tiny:1b", "context": 65536, "command": ""}
    assert "Pick what runs" in app.post_error("/api/local/save", dict(good, harness="other"))
    home.write(".local/bin/codex", FAKE_CODEX)
    os.chmod(home.path(".local/bin/codex"), 0o755)
    setup(app, server, harness="codex")
    assert {h["id"]: h["installed"] for h in app.get("/api/local")["harnesses"]}["codex"]
    secret = {"OPENAI_API_KEY": "sk-real", "CODEX_API_KEY": "real", "CODEX_HOME": "/real"}
    r = run_local(home, "local", "Find it", stdin='Look in "a.py"', **secret)
    assert r.returncode == 0 and r.stdout == "Found it in a.py:1\nROUTE: done\n"
    got = ran(home)
    env, argv = got["env"], got["argv"]
    assert "sk-real" not in env.values() and "CODEX_API_KEY" not in env and env["CODEX_HOME"] == str(home.path(".cc-profiles/local-codex"))
    assert env["HTTPS_PROXY"] == localrun.DEAD_PROXY and "127.0.0.1" in env["NO_PROXY"]  # nothing outside this computer
    assert argv[argv.index("-s") + 1] == "read-only" and "--ephemeral" in argv and "--ignore-user-config" in argv
    assert any(server.url + "/v1" in a for a in argv) and got["stdin"].startswith('Find it\n\nLook in "a.py"')
    row = app.get("/api/routing/stats?profile=default&days=30")["history"][0]
    assert row["tokens"] == 1050 and row["verdict"] == "done" and "with Codex" in row["reasons"][0]
    for mode, text in (("failed", "model overloaded"), ("garbage", "no answer")):
        r = run_local(home, "local", "Find it", FAKE_MODE=mode)
        assert r.returncode == 1 and text in r.stdout and "cc-simple instead" in r.stdout


def test_a_task_in_qwen_code(home, app_factory, server):
    basic_home(home)
    app = app_factory()
    home.write(".local/bin/qwen", FAKE_QWEN)
    os.chmod(home.path(".local/bin/qwen"), 0o755)
    setup(app, server, harness="qwen")
    r = run_local(home, "local", "Find it", OPENAI_API_KEY="sk-real", DASHSCOPE_API_KEY="sk-real", QWEN_HOME="/real")
    assert r.returncode == 0 and r.stdout == "Found it in a.py:1\nROUTE: done\n"
    got = ran(home)
    argv, env = got["argv"], got["env"]
    assert "sk-real" not in env.values() and env["QWEN_HOME"] == str(home.path(".cc-profiles/local-qwen")) and env["HTTPS_PROXY"] == localrun.DEAD_PROXY
    out = {argv[i + 1] for i, a in enumerate(argv) if a == "--exclude-tools"}
    assert "--safe-mode" in argv and {"run_shell_command", "edit", "write_file", "web_fetch"} <= out
    assert argv[argv.index("--openai-base-url") + 1] == server.url + "/v1" and argv[argv.index("--openai-api-key") + 1] == "local"
    assert got["settings"]["privacy"]["usageStatisticsEnabled"] is False
    row = app.get("/api/routing/stats?profile=default&days=30")["history"][0]
    assert row["tokens"] == 1050 and "with Qwen Code" in row["reasons"][0]
    for mode, text in (("failed", "model overloaded"), ("empty", "no answer")):
        assert text in run_local(home, "local", "Find it", FAKE_MODE=mode).stdout


def test_what_goes_wrong_sends_the_task_to_an_agent(home, app_factory, server):
    basic_home(home)
    fake_claude(home)
    app = app_factory()
    assert "off in this profile" in run_local(home, "local", "Find it").stdout
    setup(app, server, local=False)
    assert "off in this profile" in run_local(home, "local", "Find it").stdout
    save(app, local=True)
    for mode, text in (("crash", "it broke"), ("error", "API error"), ("slow", "no answer in 1 seconds")):
        r = run_local(home, "local", "Find it", FAKE_MODE=mode, CC_PROFILES_LOCAL_TIMEOUT="1" if mode == "slow" else "60")
        assert r.returncode == 1 and f"ROUTE: escalate - the local model could not do it: {text}" in r.stdout and "cc-simple instead" in r.stdout
    assert "check the result" in run_local(home, "local", "Find it", FAKE_MODE="silent").stdout
    server.models = ["other:1b"]
    assert "does not have tiny:1b" in run_local(home, "local", "Find it").stdout
    assert run_local(home, "local-session").returncode == 1
    # a file changed by hand never sends work off this computer
    path = home.path(".cc-profiles/config.json")
    cfg = json.loads(path.read_text())
    cfg["local_model"]["url"] = "https://example.com"
    path.write_text(json.dumps(cfg))
    assert "off in this profile" in run_local(home, "local", "Find it").stdout
    assert any("no local model is set up" in x for x in app.get("/api/routing?scope=default")["profiles"][0]["problems"])


def test_claude_hears_of_the_local_model_only_when_it_is_on(home, app_factory, server):
    basic_home(home)
    app = app_factory()
    setup(app, server, local=False)
    text = lambda: Session(home).hook("SessionStart")["additionalContext"]
    assert "local model" not in text()
    save(app, local=True)
    assert " local \"<title>\"" in text()
    app.post("/api/local/remove", {})
    assert "local model" not in text()


def test_the_command_and_a_whole_session(home, app_factory, server):
    basic_home(home)
    fake_claude(home)
    before = home.snapshot()
    app = app_factory()
    r = setup(app, server)
    assert "claude-local" in r["message"]
    script = home.path(".local/bin/claude-local").read_text()
    assert "managed by cc-profiles" in script and 'local-session "$@"' in script
    r = run_local(home, "local-session", "--resume", "x y")
    argv = ran(home)["argv"]
    assert argv[:2] == ["--model", "tiny:1b"] and argv[-2:] == ["--resume", "x y"]
    env = json.loads(argv[argv.index("--settings") + 1])["env"]  # wins over a project's settings
    assert env["ANTHROPIC_AUTH_TOKEN"] == "local" and {env[f"ANTHROPIC_DEFAULT_{m}_MODEL"] for m in ("HAIKU", "SONNET", "OPUS", "FABLE")} == {"tiny:1b"}

    assert "already used" in app.post_error("/api/remotes/add", {"label": "R", "host": "h", "command": "claude-local"})
    setup(app, server, command="mylocal")
    assert not home.path(".local/bin/claude-local").exists() and home.path(".local/bin/mylocal").exists()
    home.path(".local/bin/mylocal").write_text(script.replace("exec ", "exec /old"))
    app.stop()
    app = app_factory()  # an older command, as after an update: written again at start
    assert "/old" not in home.path(".local/bin/mylocal").read_text()
    app.post("/api/local/remove", {})
    assert not home.path(".local/bin/mylocal").exists() and app.get("/api/local")["settings"] is None
    app.restore_all()
    os.remove(home.path("ran.json"))
    assert not [x for x in home.path(".cc-profiles/local-claude").iterdir()]  # Claude Code's own folder, empty here
    home.path(".cc-profiles/local-claude").rmdir()
    assert home.snapshot() == before


def test_uninstall_removes_the_command(home, app_factory, server):
    basic_home(home)
    app = app_factory()
    setup(app, server)
    app.stop()
    run_cli(home, "uninstall", "--yes", CC_PROFILES_INSTALL_KIND="source")
    assert not home.path(".local/bin/claude-local").exists()
    assert "local_model" not in json.loads(home.path(".cc-profiles/config.json").read_text())


def test_the_servers_the_check_and_wrong_settings(home, app_factory, server):
    basic_home(home)
    app = app_factory()
    good = {"url": server.url, "model": "tiny:1b", "context": 65536, "command": ""}
    for change in ({"url": "https://ollama.com"}, {"model": ""}, {"model": "-x"}, {"model": "big:cloud"}, {"model": "gpt-oss:120b-cloud"},
                   {"context": 100}, {"context": "65536"}, {"command": "claude"}, {"command": "a b"}):
        assert app.post_error("/api/local/save", dict(good, **change))
    setup(app, server, command="")
    d = app.get("/api/local")
    assert next(x for x in d["servers"] if x["url"] == server.url)["models"] == ["tiny:1b"]  # not the cloud one
    check = lambda: app.get(f"/api/local/check?url={server.url}&model=tiny:1b&context=65536")
    c = check()
    assert c["ok"] and c["tools"] and c["context"] == 65536 and server.seen[0][0] == "Bearer local"
    server.tools, server.context = False, 4096
    c = check()
    assert not c["ok"] and len(c["problems"]) == 2 and "4096 tokens" in c["problems"][1]
    server.httpd.shutdown()
    server.httpd.server_close()
    assert "No answer" in check()["error"]
