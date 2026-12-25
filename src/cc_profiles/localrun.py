# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Andrea Iannarone
"""cc-profiles: Claude Code on a model that runs on this computer (`cc-profiles local`, `local-session`).

Claude Code talks to one server per process (ANTHROPIC_BASE_URL), so a subagent cannot use a local
model while its conversation is on Claude. A task for the local model is therefore a process
of its own, Claude Code, Codex or Qwen Code, which Claude starts with a command and whose report it reads:

  cc-profiles local "TITLE" < instructions   one task, read-only, then the report
  cc-profiles local-session [arguments]      a whole Claude Code session (the launcher runs this)

Both keep away from the profiles' sign-ins. With only ANTHROPIC_BASE_URL set, Claude Code would send
the claude.ai login's token to that server; so ANTHROPIC_AUTH_TOKEN is always a placeholder, every
Claude or OpenAI variable of the caller is dropped, and the configuration folder is one of its own,
which has no login. A task also gets a proxy that does not exist: Codex would otherwise fetch its
plugins from GitHub. The server must be on this computer (check_url). Like routehook.py, this module loads
neither the server nor core.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid

from . import routing
from .routehook import DATA_DIR, append, load_config, profile_of

CLAUDE_DIR = os.path.join(DATA_DIR, "local-claude")  # Claude Code's folder for the local model
CODEX_DIR = os.path.join(DATA_DIR, "local-codex")  # and Codex's
QWEN_DIR = os.path.join(DATA_DIR, "local-qwen")  # and Qwen Code's
HARNESSES = {"claude": "Claude Code", "codex": "Codex", "qwen": "Qwen Code"}  # what runs a task; a whole session is always Claude Code
DEAD_PROXY = "http://127.0.0.1:9"  # for tasks: whatever is not on this computer cannot be reached
TOKEN = "local"  # Ollama and LM Studio do not check it
NAME = "local"  # the model of a local task in the routing log
TOOLS = "Read,Grep,Glob"
QWEN_WITHOUT = ("run_shell_command", "edit", "write_file", "notebook_edit", "web_fetch", "web_search", "agent")
TASK_TIMEOUT = int(os.environ.get("CC_PROFILES_LOCAL_TIMEOUT") or 900)  # seconds; tests: less
CONTEXT_MIN, CONTEXT_DEFAULT, CONTEXT_MAX = 16384, 65536, 1048576
URL = re.compile(r"http://(127\.0\.0\.1|localhost|\[::1\])(:\d{1,5})?/?")
CLOUD = re.compile(r"[:-]cloud$", re.I)  # Ollama's names for models that run on its own servers

SYSTEM = """You complete one read-only task in the folder {cwd}, given by another agent, and report back.

- Do exactly the task. You can only find and read files in that folder: {how}, and read only what you need.
- Report only what you saw in the files, with paths and line numbers. Never guess: say what you did not find.
- Keep the report short.

""" + routing.REPORT

HOW = {"claude": "use Grep and Glob first", "codex": "use grep -rn first, then sed -n for the lines around a match",
       "qwen": "use grep_search and glob first"}


def check_url(url):
    """The server's address without a final slash, or None when it is not on this computer."""
    url = str(url or "").strip()
    return url.rstrip("/") if URL.fullmatch(url) else None


def settings(config):
    """The local model's settings in config.json, or None when it is not set up (or was edited by
    hand into something that is not on this computer)."""
    s = config.get("local_model") if isinstance(config, dict) else None
    if not isinstance(s, dict) or not check_url(s.get("url")) or not isinstance(s.get("model"), str) or not s["model"] \
            or s["model"].startswith("-") or CLOUD.search(s["model"]):
        return None
    n = s.get("context")
    return dict(s, url=check_url(s["url"]), harness=s["harness"] if s.get("harness") in HARNESSES else "claude", context=n if type(n) is int and CONTEXT_MIN <= n <= CONTEXT_MAX else CONTEXT_DEFAULT)


# --- server ------------------------------------------------------------------------
def request(url, path, body=None, timeout=3):
    """JSON from the local server. Never through a proxy, never following a redirect elsewhere."""
    class Stay(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a):
            return None
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(url + path, data=data, headers={"Content-Type": "application/json", "Authorization": "Bearer " + TOKEN,
                                                                 "anthropic-version": "2023-06-01"})
    with urllib.request.build_opener(urllib.request.ProxyHandler({}), Stay).open(req, timeout=timeout) as r:
        return json.loads(r.read(4 * 1024 * 1024))


def server_models(url, timeout=3):
    """(models on this computer, error). Ollama's cloud models are left out: they are not local."""
    try:
        rows = request(url, "/v1/models", timeout=timeout).get("data") or []
        return sorted({r["id"] for r in rows if isinstance(r, dict) and isinstance(r.get("id"), str) and not CLOUD.search(r["id"])}), ""
    except urllib.error.HTTPError as e:
        return [], f"{url} answered with error {e.code}"
    except (OSError, ValueError, AttributeError):
        return [], f"no model server answers at {url}"


# --- Claude Code -------------------------------------------------------------------
def variables(s):
    """What points Claude Code, with every model name it may use, to the local model."""
    out = {"ANTHROPIC_BASE_URL": s["url"], "ANTHROPIC_AUTH_TOKEN": TOKEN, "ANTHROPIC_API_KEY": "", "ANTHROPIC_MODEL": s["model"],
           "CLAUDE_CODE_SUBAGENT_MODEL": s["model"], "CLAUDE_CODE_MAX_CONTEXT_TOKENS": str(s["context"]),
           "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1", "CLAUDE_CODE_ATTRIBUTION_HEADER": "0"}
    out.update({f"ANTHROPIC_DEFAULT_{m.upper()}_MODEL": s["model"] for m in routing.MODELS})
    return out


def environment(s):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("ANTHROPIC_", "CLAUDE", "OPENAI_", "CODEX_", "QWEN_", "DASHSCOPE_", "GEMINI_", "GOOGLE_"))}
    env.update(variables(s), CLAUDE_CONFIG_DIR=CLAUDE_DIR, CODEX_HOME=CODEX_DIR, QWEN_HOME=QWEN_DIR,
               QWEN_CODE_SYSTEM_SETTINGS_PATH=os.path.join(QWEN_DIR, "cc-profiles.json"))
    for key in ("NO_PROXY", "no_proxy"):  # a proxy would take the requests off this computer
        env[key] = ",".join(x for x in (env.get(key), "127.0.0.1,localhost,::1") if x)
    return env


def program(name):
    extra = os.environ.get("CC_PROFILES_TOOL_DIRS", "/opt/homebrew/bin:/usr/local/bin")  # as in core.find_tool()
    path = os.pathsep.join(x for x in (os.environ.get("PATH", ""), os.path.expanduser("~/.local/bin"), extra) if x)
    return shutil.which(name, path=path)


def codex_command(s, system, cwd):
    """codex exec, read-only: its sandbox refuses every write and the network to the commands it runs.
    The provider is written out, since --oss would download a model the server does not have."""
    text = lambda x: json.dumps(x, ensure_ascii=False)  # a JSON string is a TOML string
    provider = "{name=\"Local\",base_url=%s,wire_api=\"responses\"}" % text(s["url"] + "/v1")
    options = ['model_provider="cclocal"', "model_providers.cclocal=" + provider, f"model_context_window={s['context']}",
               'approval_policy="never"', 'web_search="disabled"', "analytics.enabled=false", "check_for_update_on_startup=false",
               "developer_instructions=" + text(system)]
    return [program("codex"), "exec", "-m", s["model"], "-s", "read-only", "--skip-git-repo-check", "--ephemeral", "--ignore-user-config",
            "--ignore-rules", "--disable", "plugins", "--disable", "apps", "--json", "-C", cwd] + [x for o in options for x in ("-c", o)] + ["-"]


def claude_command(s, system, cwd):
    """claude -p. --restricted: no settings files, no commands, and files only in this folder. dontAsk:
    what is not allowed is refused, since nobody is there to answer."""
    return [program("claude"), "-p", "--model", s["model"], "--restricted", "--strict-mcp-config", "--tools", TOOLS, "--permission-mode",
            "dontAsk", "--no-session-persistence", "--output-format", "json", "--system-prompt", system]


def qwen_command(s, system, cwd):
    """qwen, read-only. --safe-mode ignores the project's settings, hooks and MCP servers; the tools that
    write, run commands or go online are taken away by name, since --core-tools does nothing there. Files
    outside this folder need a confirmation nobody can give, so they are refused."""
    path = os.path.join(QWEN_DIR, "cc-profiles.json")  # Qwen Code's highest settings: above a project's
    with open(path + ".tmp", "w") as f:
        json.dump({"privacy": {"usageStatisticsEnabled": False}, "telemetry": {"enabled": False}, "general": {"enableAutoUpdate": False},
                   "model": {"catalogRefresh": False, "generationConfig": {"contextWindowSize": s["context"], "timeout": TASK_TIMEOUT * 1000}}}, f)
    os.replace(path + ".tmp", path)
    return [program("qwen"), "--safe-mode", "--auth-type", "openai", "--openai-base-url", s["url"] + "/v1", "--openai-api-key", TOKEN,
            "-m", s["model"], "--approval-mode", "default", "--chat-recording=false", "-o", "json", "--system-prompt", system] \
        + [x for t in QWEN_WITHOUT for x in ("--exclude-tools", t)]


def claude_report(text, model):
    """(report, error, usage) from claude -p's JSON."""
    got = json.loads(text)
    usage = {m: [int(u.get(k) or 0) for k in ("inputTokens", "outputTokens", "cacheCreationInputTokens", "cacheReadInputTokens")]
             for m, u in (got.get("modelUsage") or {}).items()}
    report = got.get("result") if isinstance(got.get("result"), str) else ""
    return ("", report or "the model gave no answer", usage) if got.get("is_error") else (report, "", usage)


def qwen_report(text, model):
    """(report, error, usage) from qwen's JSON: a list of messages, the result last. Its input tokens include the cached ones."""
    got = json.loads(text)[-1]
    u, report = got.get("usage") or {}, got.get("result") if isinstance(got.get("result"), str) else ""
    cached = int(u.get("cache_read_input_tokens") or 0)
    usage = {model: [max(0, int(u.get("input_tokens") or 0) - cached), int(u.get("output_tokens") or 0), 0, cached]}
    if got.get("is_error"):
        return "", str((got.get("error") or {}).get("message") or report or "the model gave no answer"), usage
    return report, "", usage


def codex_report(text, model):
    """(report, error, usage) from codex exec's events. Its input tokens include the cached ones."""
    report, error, usage = "", "", {}
    for line in text.splitlines():
        e = json.loads(line)
        item = e.get("item") or {}
        if e.get("type") == "item.completed" and item.get("type") == "agent_message":
            report = item.get("text") or ""
        elif e.get("type") == "turn.completed":
            u = e.get("usage") or {}
            cached, written = int(u.get("cached_input_tokens") or 0), int(u.get("cache_write_input_tokens") or 0)
            usage[model] = [max(0, int(u.get("input_tokens") or 0) - cached - written), int(u.get("output_tokens") or 0), written, cached]
        elif e.get("type") == "turn.failed":
            error = str((e.get("error") or {}).get("message") or "the turn failed")
    return report, error, usage


RUN = {"claude": (CLAUDE_DIR, claude_command, claude_report), "codex": (CODEX_DIR, codex_command, codex_report),
       "qwen": (QWEN_DIR, qwen_command, qwen_report)}


def run_task(s, title, prompt, cwd):
    """{report, verdict, why, usage, error} of one task."""
    out = {"report": "", "verdict": "", "why": "", "usage": {}, "error": ""}
    folder, command, read = RUN[s["harness"]]
    models, error = server_models(s["url"])
    if not error and s["model"] not in models:
        error = f"the local server does not have {s['model']}"
    if not error and not program(s["harness"]):
        error = f"{s['harness']} was not found"
    if error:
        return dict(out, error=error)
    env = environment(s)
    env.update({k: DEAD_PROXY for k in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy")})
    os.makedirs(folder, mode=0o700, exist_ok=True)
    system = SYSTEM.format(cwd=cwd, how=HOW[s["harness"]])
    text = f"{title}\n\n{prompt}".strip() + f"\n\n{routing.REPORT}"  # said again last: small models forget it in the system prompt
    try:
        p = subprocess.run(command(s, system, cwd), input=text, capture_output=True, text=True,
                           errors="replace", timeout=TASK_TIMEOUT, env=env, cwd=cwd)
    except subprocess.TimeoutExpired:
        return dict(out, error=f"no answer in {TASK_TIMEOUT} seconds")
    except OSError as e:
        return dict(out, error=str(e))
    try:
        report, error, out["usage"] = read(p.stdout, s["model"])
    except (ValueError, AttributeError, TypeError, LookupError):
        report, error = "", ""
    if error or not report.strip():
        last = (p.stderr.strip().splitlines() or [f"{HARNESSES[s['harness']]} ended with code {p.returncode} and no answer"])[-1]
        return dict(out, error=(error or last).strip()[:300])
    said, why = routing.verdict(report)
    return dict(out, report=report.strip(), verdict=said, why=why)


def log_task(pid, title, cwd, s, r, seconds):
    """The task in the routing log, in the same three events as an agent's."""
    call = "local-" + uuid.uuid4().hex[:12]
    base = {"session": os.environ.get("CLAUDE_CODE_SESSION_ID") or call}
    append(pid, dict(base, ev="decision", call=call, action="route", level="simple", model=NAME, points=None, rule="", escalation=0,
                     reasons=[f"given to the local model, with {HARNESSES[s['harness']]}"], type="", title=title[:200], parent="", project=os.path.basename(cwd), mode=""))
    append(pid, dict(base, ev="start", call=call, agent=call, model=s["model"]))
    append(pid, dict(base, ev="stop", agent=call, verdict="escalate" if r["error"] else r["verdict"], why=r["error"] or r["why"],
                     usage=r["usage"], transcript="", seconds=round(seconds)))


def task(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print('usage: cc-profiles local "TITLE" < instructions\n\nGives a read-only task in this folder to the local model set up in the '
              "Routing tab, and prints its report.")
        return 0 if argv else 2
    config = load_config()
    found, s = profile_of(config), settings(config)
    cfg = routing.effective(config, found[0] if found else None)
    if not s or not found or not (cfg["enabled"] and cfg["local"]):
        print("The local model is off in this profile: use cc-simple. It is turned on in cc-profiles, the Routing tab.")
        return 1
    title = " ".join(" ".join(argv).split())
    prompt = "" if sys.stdin is None or sys.stdin.isatty() else sys.stdin.read()
    cwd, start = os.getcwd(), time.time()
    r = run_task(s, title, prompt, cwd)
    try:
        log_task(found[0], title, cwd, s, r, time.time() - start)
    except OSError:
        pass  # the report matters more than its line in the log
    if r["report"]:
        print(r["report"])
    if r["error"]:
        print(f"ROUTE: escalate - the local model could not do it: {r['error']}")
    if r["error"] or r["verdict"] == "escalate":
        print("Give this task to cc-simple instead.")
    elif not r["verdict"]:
        print("(The local model did not say whether the task is complete: check the result.)")
    return 1 if r["error"] else 0


def session(argv):
    """Claude Code, all of it, on the local model. The variables are also given as settings, which
    win over the env of a project's settings files."""
    s = settings(load_config())
    if not s:
        print("No local model is set up: open cc-profiles, the Routing tab.", file=sys.stderr)
        return 1
    models, error = server_models(s["url"])
    if error or s["model"] not in models:
        print(f"{error or 'The local server does not have ' + s['model']}. Start Ollama or LM Studio, or change the model in cc-profiles, "
              "the Routing tab.", file=sys.stderr)
        return 1
    exe = program("claude")
    if not exe:
        print("claude was not found: install Claude Code first.", file=sys.stderr)
        return 127
    os.makedirs(CLAUDE_DIR, mode=0o700, exist_ok=True)
    os.execve(exe, [exe, "--model", s["model"], "--settings", json.dumps({"env": variables(s)})] + argv, environment(s))


def main(argv):
    return session(argv[1:]) if argv[0] == "local-session" else task(argv[1:])
