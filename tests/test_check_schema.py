"""Tests for scripts/check_settings_schema.py, on small fake pages written from what
cc-profiles knows, in the same shapes as Claude Code's documentation."""
import importlib.util
import subprocess
import sys

import pytest

from conftest import ROOT

SCRIPT = ROOT / "scripts" / "check_settings_schema.py"
spec = importlib.util.spec_from_file_location("check_settings_schema", SCRIPT)
chk = importlib.util.module_from_spec(spec)
spec.loader.exec_module(chk)

sys.path.insert(0, str(ROOT / "src"))
from cc_profiles.hooks import HOOK_EVENTS  # noqa: E402
from cc_profiles.settings import SETTING_FIELDS  # noqa: E402
from cc_profiles.slashcommands import BUILTIN_COMMANDS, BUILTIN_SKILLS  # noqa: E402

TYPES = {"enum": "string, one of:", "bool": "Boolean", "string": "string, any text", "number": "number of days",
         "list": "array of strings", "other": "object with keys"}


def entry(key, kind, scope, values=(), extra="", default="unset"):
    return key, scope, (f"### `{key}`\n\nWhat it does. {extra}\n\n* **Scope**: [`{scope}`](#scopes)\n* **Type**: {TYPES[kind]}\n"
                        + "".join(f'  * `"{v}"`: a value\n' for v in values) + "* **Default**: " + default + "\n\n")


def settings_page(change=None, drop=(), extra=()):
    """The settings reference: change {key: (kind, scope, values)} overrides an entry."""
    change, entries = change or {}, []
    for fd in SETTING_FIELDS:
        key = fd["key"]
        if key in drop or key in chk.UNDOCUMENTED or key.startswith("voice."):
            continue
        scope = "Global config" if fd.get("file") == "global" and key not in chk.WRITTEN_IN_GLOBAL else "Any file"
        entries.append(entry(key, *change.get(key, (chk.expected_kind(fd), scope, chk.option_values(fd)))))
    entries.append(entry("voice", "other", "Any file", ("hold", "tap"), "`enabled`, `mode` and `autoSubmit`."))
    entries += [entry(f"filler{i}", "bool", "Managed") for i in range(chk.MIN_KEYS)] + list(extra)
    rows = "".join(f"| [`{k}`](#{k.lower()}) | About \\| it | Topic | {s} |\n" for k, s, _ in entries)
    return ("# All settings\n\n| Key | Description | Topic | Scope |\n| :- | :- | :- | :- |\n" + rows + "\n## Entries\n\n"
            + "".join(t for *_, t in entries))


def commands_page(drop=(), extra=(), hints=None):
    rows = [(n, h, d) for _, items in BUILTIN_COMMANDS for n, h, d, _ in items]
    rows += [(n, h, "**[Skill](https://x).** " + d) for n, h, d in BUILTIN_SKILLS]
    out = "| Command | Purpose |\n| :- | :- |\n"
    for n, h, d in [r for r in rows if r[0] not in drop] + list(extra):
        h = (hints or {}).get(n, h).replace("|", "\\|")
        out += f"| `/{n}{' ' + h if h else ''}` | {d} |\n"
    return out


def hooks_page(drop=(), extra=()):
    events = [e for e, _ in HOOK_EVENTS if e not in drop] + list(extra)
    return ("| Event | When it fires |\n| :- | :- |\n" + "".join(f"| `{e}` | When |\n" for e in events)
            + "\n| Event | Matcher |\n| :- | :- |\n| `NotAnEvent` | x |\n")


def run(folder, settings=None, commands=None, hooks=None, *args):
    folder.mkdir(exist_ok=True)
    for name, text in (("settings-reference.md", settings or settings_page()), ("commands.md", commands or commands_page()),
                       ("hooks.md", hooks or hooks_page()), ("CHANGELOG.md", "# Changelog\n\n## 9.9.9\n- x\n\n## 9.9.8\n")):
        (folder / name).write_text(text, encoding="utf-8")
    return subprocess.run([sys.executable, str(SCRIPT), "--docs", str(folder), *args], capture_output=True, text=True)


def test_matching_docs_report_no_differences(tmp_path):
    r = run(tmp_path / "docs")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Claude Code **9.9.9**" in r.stdout and "No differences" in r.stdout


def test_reports_values_types_moves_and_missing_keys(tmp_path):
    r = run(tmp_path / "docs", settings_page(change={
        "autoUpdatesChannel": ("enum", "Any file", ["latest", "beta"]),
        "spinnerTipsEnabled": ("string", "Any file", []),
        "verbose": ("bool", "Global config", []),
        "copyOnSelect": ("bool", "Any file", []),
    }, drop=("awaySummaryEnabled",)))
    assert r.returncode == 1
    out = r.stdout
    assert "`autoUpdatesChannel` (Auto-update channel): new values `beta`; values no longer listed `stable`" in out
    assert "`spinnerTipsEnabled` (Show tips): type changed: the reference says string, the field expects bool" in out
    assert "`verbose` (Verbose output): moved: it is now in .claude.json" in out
    assert "`copyOnSelect` (Copy on select): moved: it is now in settings.json" in out
    assert "`awaySummaryEnabled` (Session recap): missing from the settings reference" in out
    assert f"Unchanged: {len(SETTING_FIELDS) - 5} of {len(SETTING_FIELDS)} fields" in out


def test_reports_a_default_that_changed(tmp_path):
    page = settings_page(drop=("showTurnDuration",), extra=[entry("showTurnDuration", "bool", "Any file", default="`false`")])
    r = run(tmp_path / "docs", page)
    assert r.returncode == 1 and "(Show turn duration): the default is now `false`" in r.stdout


def test_values_left_out_on_purpose_are_not_new(tmp_path):
    fd = next(f for f in SETTING_FIELDS if f["key"] == "permissions.defaultMode")
    r = run(tmp_path / "docs", settings_page(change={
        fd["key"]: ("enum", "Any file", chk.option_values(fd) + ["bypassPermissions"])}))
    assert r.returncode == 0, r.stdout


def test_reports_new_settings_of_the_config_panel(tmp_path):
    r = run(tmp_path / "docs", settings_page(extra=[
        entry("shinyToggle", "bool", "Any file", extra="Appears in `/config` as **Shiny**."),
        entry("dialogExpiry", "bool", "Any file", extra="Appears in `/config` as **Expiry**."),  # left out on purpose
        entry("quietKey", "bool", "Any file")]))
    assert r.returncode == 1
    assert "New setting `shinyToggle`" in r.stdout and "dialogExpiry" not in r.stdout and "quietKey" not in r.stdout


def test_reports_new_changed_and_removed_commands_and_events(tmp_path):
    r = run(tmp_path / "docs", commands=commands_page(
        drop=("recap", "simplify"), hints={"compact": "[a|b]"},
        extra=[("teleport", "", "Left out on purpose"), ("brand-new", "<x>", "New"), ("old", "", "Removed in v9"),
               ("fresh-skill", "", "**[Skill](https://x).** New")]),
        hooks=hooks_page(drop=("Stop",), extra=("Brewed",)))
    assert r.returncode == 1
    out = r.stdout
    assert "New command `/brand-new`" in out and "New skill `/fresh-skill`" in out
    assert "teleport" not in out and "`/old`" not in out
    assert "`/recap` is not in the commands page any more" in out and "`/simplify` is not in" in out
    assert "`/compact` now takes `[a|b]` (here `[instructions]`)" in out
    assert "New event `Brewed`" in out and "Event `Stop` is gone" in out and "NotAnEvent" not in out


@pytest.mark.parametrize("page, says", [("settings", "settings reference has 0 entries"),
                                        ("commands", "commands page has 0 commands"), ("hooks", "hooks page lists 0 events")])
def test_a_page_with_another_layout_exits_2(tmp_path, page, says):
    out = tmp_path / "report.md"
    folder = tmp_path / "docs"
    r = run(folder, **{page: "# Something else\n"})
    assert r.returncode == 2 and says in r.stderr
    r = subprocess.run([sys.executable, str(SCRIPT), "--docs", str(folder), "--output", str(out)], capture_output=True, text=True)
    assert r.returncode == 2 and says in out.read_text()  # the weekly workflow puts it in the issue


def test_a_missing_page_exits_2(tmp_path):
    r = subprocess.run([sys.executable, str(SCRIPT), "--docs", str(tmp_path)], capture_output=True, text=True)
    assert r.returncode == 2 and "settings-reference.md could not be read" in r.stderr
