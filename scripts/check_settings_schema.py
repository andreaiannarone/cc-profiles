#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Andrea Iannarone
"""Check what cc-profiles knows of Claude Code against Claude Code's own documentation.

    python scripts/check_settings_schema.py [--docs FOLDER] [--output report.md]

It downloads four public pages (SOURCES), or reads them from FOLDER, prints a Markdown
report and exits with 1 when something differs, 2 when a page cannot be read or no longer
looks like this script expects, 0 when everything matches.

- SETTING_FIELDS (settings.py) against the settings reference: keys that are gone, a type or
  a list of values that changed, a key that moved between settings.json and .claude.json,
  and settings the reference places in the /config panel that this project does not know.
- BUILTIN_COMMANDS and BUILTIN_SKILLS (slashcommands.py) against the commands page.
- HOOK_EVENTS (hooks.py) against the hooks page.

Until 2.1.352 or so the same facts were read from the JavaScript inside the Claude Code
binary; it now ships compiled, with no source to read.
"""

import argparse
import os
import re
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

SOURCES = {
    "settings-reference.md": "https://code.claude.com/docs/en/settings-reference.md",
    "commands.md": "https://code.claude.com/docs/en/commands.md",
    "hooks.md": "https://code.claude.com/docs/en/hooks.md",
    "CHANGELOG.md": "https://raw.githubusercontent.com/anthropics/claude-code/main/CHANGELOG.md",
}
# Settings of the /config panel that the Settings tab leaves out on purpose.
CONFIG_LEFT_OUT = {
    "agentPushNotifEnabled", "askUserQuestionTimeout", "autoContinueAtUsageLimit", "claudeInChromeDefaultEnabled",
    "defaultToAgentsView", "dialogExpiry", "enableWorkflows", "inputNeededNotifEnabled", "leftArrowOpensAgents",
    "remoteControlAtStartup", "switchModelsOnFlag", "workflowKeywordTriggerEnabled",
}
# Fields the reference does not list, checked by hand.
UNDOCUMENTED = {"defaultView"}
# Values Claude Code accepts that the Settings tab leaves out on purpose: not reported as new.
LEFT_OUT = {
    # bypassPermissions: only from the command line, never as a saved default; manual: the same as default
    "permissions.defaultMode": {"bypassPermissions", "manual"},
    "theme": {"custom:<slug>"},  # a custom theme already set is kept
}
# "Any file" in the reference, but /config still writes it in .claude.json.
WRITTEN_IN_GLOBAL = {"respectGitignore"}
# Commands and skills left out of the Commands tab on purpose: for one kind of account or setup
# (Bedrock, Vertex, Enterprise, cloud sessions, Slack…), an alias, or here for a few weeks only.
COMMANDS_LEFT_OUT = {
    "access", "agents", "artifacts", "auto-mode-setup", "autofix-pr", "big-bets", "buddy", "cd", "color", "desktop",
    "heapdump", "import", "install-slack-app", "list-agents", "mobile", "passes", "project", "radio",
    "rate-limit-options", "remote-control", "remote-env", "review", "setup-bedrock", "setup-vertex", "stickers",
    "stop", "tags", "team-onboarding", "teleport", "ultrareview", "usage-credits", "web-setup", "workflows",
}
SKILLS_LEFT_OUT = {
    "artifact-capabilities", "artifact-diagramming", "claude-approvals", "dataviz", "design", "design-sync",
    "eval-builder", "verify", "workflow-authoring",
}
# What they take is too long for the table: shortened there.
HINT_SHORTENED = {"claude-api", "code-review"}
# Fewer than these and the page is not what it was: nothing is compared.
MIN_KEYS, MIN_COMMANDS, MIN_EVENTS = 100, 50, 15


class SchemaError(Exception):
    """A page does not look like this script understands."""


def load(folder=None):
    """{name: text} of every page in SOURCES, downloaded or read from a folder."""
    pages = {}
    for name, url in SOURCES.items():
        try:
            if folder:
                with open(os.path.join(folder, name), encoding="utf-8") as f:
                    pages[name] = f.read()
            else:
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; docs-check)"})
                with urllib.request.urlopen(req, timeout=30) as r:
                    pages[name] = r.read().decode("utf-8")
        except (OSError, ValueError) as e:
            raise SchemaError(f"{name} could not be read ({e}).")
    return pages


def parse_type(section):
    """(kind, values) from an entry's Type line and the values listed under it."""
    m = re.search(r"^\* \*\*Type\*\*: (.*)$((?:\n  .*)*)", section, re.M)
    if not m:
        return "other", []
    text = m.group(1)
    if text.startswith("string, one of"):
        return "enum", re.findall(r'^  \* `"([^"]*)"`', m.group(2), re.M)
    for start, kind in (("Boolean", "bool"), ("string", "string"), ("number", "number"), ("array", "list")):
        if text.startswith(start):
            return kind, []
    return "other", []


def parse_settings(text):
    """{key: {"scope", "kind", "values", "config", "text"}} from the settings reference."""
    scopes = dict(re.findall(r"^\| \[`([^`]+)`\]\([^)]*\) \|.*\| ([^|]+?) \|$", text, re.M))
    out = {}
    for m in re.finditer(r"^### `([^`]+)`\n(.*?)(?=^#{2,3} |\Z)", text, re.M | re.S):
        key, section = m.group(1), m.group(2)
        if key in scopes:
            kind, values = parse_type(section)
            out[key] = {"scope": scopes[key], "kind": kind, "values": values, "text": section,
                        "config": bool(re.search(r"[Aa]ppears in `/config`", section))}
    if len(out) < MIN_KEYS:
        raise SchemaError(f"The settings reference has {len(out)} entries this script can read, fewer than {MIN_KEYS}.")
    return out


def parse_commands(text):
    """{name: {"hint", "skill", "removed"}} from the table of the commands page."""
    out = {}
    for m in re.finditer(r"^\| `/([a-z0-9-]+)(?: ([^`]*))?` \| (.*) \|$", text, re.M):
        name, hint, desc = m.group(1), (m.group(2) or "").replace("\\|", "|").strip(), m.group(3)
        out[name] = {"hint": hint, "skill": desc.startswith("**[Skill]"), "removed": desc.startswith("Removed")}
    if len(out) < MIN_COMMANDS:
        raise SchemaError(f"The commands page has {len(out)} commands this script can read, fewer than {MIN_COMMANDS}.")
    return out


def parse_events(text):
    """The events of the hooks page: the first column of the table that lists them all."""
    m = re.search(r"^\| Event +\| .*\n\|[ :|-]+\n((?:\| `\w+` .*\n)+)", text, re.M)
    events = re.findall(r"^\| `(\w+)`", m.group(1), re.M) if m else []
    if len(events) < MIN_EVENTS:
        raise SchemaError(f"The hooks page lists {len(events)} events this script can read, fewer than {MIN_EVENTS}.")
    return events


def parse_version(text):
    m = re.search(r"^## (\d+\.\d+\.\d+)", text, re.M)
    return m.group(1) if m else None


def option_values(fd):
    return [o[0] if isinstance(o, (list, tuple)) else o for o in fd.get("options") or []]


def expected_kind(fd):
    if fd["type"] == "select":
        return "string" if isinstance(fd.get("options"), str) else "enum"
    if fd["type"] == "bool":
        return "string" if "off_value" in fd else "bool"
    return {"text": "string"}.get(fd["type"], fd["type"])


def fmt(values):
    return ", ".join(f"`{v}`" for v in values)


def check_field(fd, docs):
    """What differs between a field and its entry in the reference."""
    key, entry = fd["key"], docs.get(fd["key"])
    if not entry and "." in key:  # described inside its object's entry, as voice.mode in voice
        parent, leaf = key.rsplit(".", 1)
        if parent in docs:
            text = docs[parent]["text"]
            lost = [v for v in option_values(fd) if f'`"{v}"`' not in text]
            return ([] if f"`{leaf}`" in text else [f"no longer described in `{parent}`"]) + (
                [f"values no longer listed {fmt(lost)}"] if lost else [])
    if not entry:
        return [] if key in UNDOCUMENTED else ["missing from the settings reference (removed or renamed)"]
    if fd.get("deprecated"):  # kept only so it can be removed: it still exists
        return []
    out = []
    in_global, ours_global = entry["scope"] == "Global config", fd.get("file") == "global"
    if in_global != ours_global and key not in WRITTEN_IN_GLOBAL:
        out.append("moved: it is now in " + (".claude.json" if in_global else "settings.json"))
    want = expected_kind(fd)
    if entry["kind"] != want:
        out.append(f"type changed: the reference says {entry['kind']}, the field expects {want}")
    elif want == "enum":
        ours = option_values(fd)
        added = [v for v in entry["values"] if v not in ours and v not in LEFT_OUT.get(key, ())]
        removed = [v for v in ours if v not in entry["values"]]
        out += [f"new values {fmt(added)}"] if added else []
        out += [f"values no longer listed {fmt(removed)}"] if removed else []
    default = re.search(r"^\* \*\*Default\*\*: `(true|false)`", entry["text"], re.M)
    if default and fd["type"] == "bool" and fd.get("default") is not (default.group(1) == "true"):
        out.append(f"the default is now `{default.group(1)}`")
    return out


def check(pages):
    """[(section title, [lines])] of everything that differs, and how many fields match."""
    from cc_profiles.hooks import HOOK_EVENTS
    from cc_profiles.settings import SETTING_FIELDS
    from cc_profiles.slashcommands import BUILTIN_COMMANDS, BUILTIN_SKILLS
    docs = parse_settings(pages["settings-reference.md"])
    fields, ok = [], 0
    for fd in SETTING_FIELDS:
        issues = check_field(fd, docs)
        ok += not issues
        if issues:
            fields.append(f"- `{fd['key']}` ({fd['label']}): " + "; ".join(issues))
    known = {fd["key"] for fd in SETTING_FIELDS} | CONFIG_LEFT_OUT
    panel = [f"- New setting `{k}`: add it to `SETTING_FIELDS`, or to `CONFIG_LEFT_OUT`"
             for k, e in docs.items() if e["config"] and k not in known]

    table = parse_commands(pages["commands.md"])
    ours = {n: h for _, items in BUILTIN_COMMANDS for n, h, *_ in items}
    ours.update({n: h for n, h, _ in BUILTIN_SKILLS})
    aliases = {a for _, items in BUILTIN_COMMANDS for *_, al in items for a in al}
    left_out = COMMANDS_LEFT_OUT | SKILLS_LEFT_OUT
    cmds = []
    for n, c in table.items():
        if n in ours and c["removed"]:
            cmds.append(f"- `/{n}` was removed: take it out")
        elif n in ours and c["hint"] != ours[n] and n not in HINT_SHORTENED:
            cmds.append(f"- `/{n}` now takes `{c['hint'] or 'nothing'}` (here `{ours[n] or 'nothing'}`)")
        elif n not in ours and not c["removed"] and n not in left_out | aliases:
            cmds.append(f"- New {'skill' if c['skill'] else 'command'} `/{n}`: add it to "
                        + ("`BUILTIN_SKILLS`, or to `SKILLS_LEFT_OUT`" if c["skill"]
                           else "`BUILTIN_COMMANDS`, or to `COMMANDS_LEFT_OUT`"))
    cmds += [f"- `/{n}` is not in the commands page any more: take it out" for n in ours if n not in table]

    events, mine = parse_events(pages["hooks.md"]), [e for e, _ in HOOK_EVENTS]
    hooks = [f"- New event `{e}`: add it to `HOOK_EVENTS`" for e in events if e not in mine]
    hooks += [f"- Event `{e}` is gone" for e in mine if e not in events]
    sections = [("Fields", fields), ("/config panel", panel), ("Slash commands and bundled skills", cmds), ("Hooks", hooks)]
    return [(t, lines) for t, lines in sections if lines], ok, len(SETTING_FIELDS)


def report(version, checked, sections, ok, total):
    lines = ["# Claude Code settings check", "",
             f"The documentation of Claude Code **{version or 'unknown version'}**, compared with what cc-profiles knows "
             f"(last checked against {checked}).", ""]
    if not sections:
        lines += ["No differences: settings, commands and hook events all match.", ""]
    for title, items in sections:
        lines += [f"## {title}", "", *items, ""]
    lines += [f"Unchanged: {ok} of {total} fields.", ""]
    if sections:
        lines += ["Next: follow `.claude/skills/check-settings-schema/SKILL.md`.", ""]
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Check cc-profiles' settings, commands and hook events against Claude Code's docs.")
    ap.add_argument("--docs", metavar="FOLDER", help="read the pages from this folder instead of downloading them")
    ap.add_argument("--output", help="also write the report to this file")
    args = ap.parse_args(argv)
    from cc_profiles.settings import SCHEMA_VERSION
    try:
        pages = load(args.docs)
        sections, ok, total = check(pages)
        text, code = report(parse_version(pages["CHANGELOG.md"]), SCHEMA_VERSION, sections, ok, total), 1 if sections else 0
    except SchemaError as e:
        text, code = f"{e} Nothing was compared: check the page, then scripts/check_settings_schema.py.\n", 2
    print(text, file=sys.stderr if code == 2 else sys.stdout)
    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(text)
    return code


if __name__ == "__main__":
    sys.exit(main())
