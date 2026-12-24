# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Andrea Iannarone
"""cc-profiles: Claude Code settings."""

import glob
import json
import os

from .core import (
    skip_missing,
    ApiError,
    Backup,
    load_settings,
    parse_memory,
    pretty,
    profile,
    profiles,
    read_json,
    write_json,
    write_text,
)

# ---------------------------------------------------------------------------
# Claude Code settings
# ---------------------------------------------------------------------------
# Dropdown options come from Claude Code's settings reference
# (code.claude.com/docs/en/settings-reference, as of SCHEMA_VERSION): where it only accepts
# some values there is a dropdown, where it accepts any string a free text field.
SCHEMA_VERSION = "2.1.358"
# Built-in output styles and their descriptions, as in the Claude Code binary. "default"
# is left out: it is the same as no value ("— default —" in the UI); field_options()
# still lists it when a profile has it set explicitly.
BUILTIN_STYLES = [
    ("Proactive", "Proactive", "Executes immediately, minimizes interruptions and prefers action over planning"),
    ("Concise", "Concise", "Responds tersely, leading with results and skipping preamble and narration"),
    ("Explanatory", "Explanatory", "Explains its implementation choices and codebase patterns"),
    ("Learning", "Learning", "Pauses and asks you to write small pieces of code for hands-on practice"),
]
# The fields of Claude Code's /config panel, in groups, plus the attribution texts.
# "file": "global" marks the keys /config keeps in .claude.json (the profile's global
# config) instead of settings.json; "also_settings" ones are edited where a settings
# file already has them. "legacy_global" marks the keys Claude Code moved from .claude.json
# to settings.json: an old value left there still counts while no settings file has the key,
# so it is read, but a new value goes to settings.json, and going back to the default clears
# both. "default" is Claude Code's value when the key is missing;
# "drop_default" fields are removed rather than set to it, as /config does.
_ON = {"type": "bool", "default": True}
_OFF = {"type": "bool", "default": False}
_GLOBAL = {"file": "global"}
_MOVED = {"legacy_global": True}
SETTING_FIELDS = [
    # model and replies
    dict(_ON, group="Replies", key="alwaysThinkingEnabled", label="Thinking mode", drop_default=True,
         help="Claude reasons before answering"),
    {"group": "Replies", "key": "outputStyle", "type": "select", "label": "Output style",
     "default_desc": "Claude Code's standard behavior",
     "help": "Built-in styles plus the profile's custom ones (output-styles/)", "options": "styles"},
    {"group": "Replies", "key": "language", "type": "text", "label": "Language",
     "help": "Language of the replies, e.g. English, Italiano", "suggest": []},
    dict(_ON, group="Replies", key="promptSuggestionEnabled", label="Prompt suggestions", drop_default=True,
         help="Suggest what to ask next"),
    dict(_ON, group="Replies", key="awaySummaryEnabled", label="Session recap", drop_default=True,
         help="A summary of what happened while you were away"),
    dict(_ON, **_MOVED, group="Replies", key="autoCompactEnabled", label="Auto-compact",
         help="Compact the conversation when the context fills up"),
    dict(_ON, group="Replies", key="precomputeCompactionEnabled", label="Precompute compaction",
         help="Prepare the compaction in advance, so it takes less time"),
    dict(_ON, group="Replies", key="idleCompaction", label="Idle compaction",
         help="Compact a long conversation while the session is idle"),
    dict(_ON, **_MOVED, group="Replies", key="fileCheckpointingEnabled", label="Rewind code (checkpoints)",
         help="Keep snapshots of the files Claude edits, to undo them with /rewind"),
    {"group": "Replies", "key": "permissions.defaultMode", "type": "select", "default": "default", "label": "Default permission mode",
     "help": "How a session starts: asking first, planning, or editing on its own",
     "options": [("default", "Ask before acting"), ("plan", "Plan mode"), ("acceptEdits", "Accept edits"),
                 ("auto", "Auto"), ("dontAsk", "Don't ask")]},
    dict(_ON, group="Replies", key="useAutoModeDuringPlan", label="Use auto mode during plan",
         help="Plan mode runs with auto mode's permissions"),
    dict(_ON, group="Replies", key="enableArtifact", label="Artifacts", drop_default=True,
         help="Claude can publish pages to claude.ai; off, it never does"),
    # interface
    {"group": "Interface", "key": "theme", "type": "select", "default": "dark", "label": "Theme", "legacy_global": True,
     "help": "Colors of the terminal UI; custom themes (custom:…) are kept",
     "options": [("auto", "Auto"), ("dark", "Dark"), ("light", "Light"), ("dark-daltonized", "Dark, colorblind-friendly"),
                 ("light-daltonized", "Light, colorblind-friendly"), ("dark-ansi", "Dark, ANSI colors only"),
                 ("light-ansi", "Light, ANSI colors only")]},
    dict(_ON, group="Interface", key="spinnerTipsEnabled", label="Show tips", help="Tips while Claude works"),
    dict(_OFF, group="Interface", key="prefersReducedMotion", label="Reduce motion", help="Fewer animations"),
    dict(_OFF, **_MOVED, group="Interface", key="verbose", label="Verbose output", help="Show tool calls and results in full"),
    dict(_ON, **_MOVED, group="Interface", key="terminalProgressBarEnabled", label="Terminal progress bar",
         help="Progress in the terminal's tab or title bar, where the terminal supports it"),
    dict(_ON, **_MOVED, group="Interface", key="showTurnDuration", label="Show turn duration",
         help="How long each reply took"),
    {"group": "Interface", "key": "timeFormat", "type": "select", "default": "auto", "label": "Time format", "help": "How times are shown",
     "options": [("auto", "Auto"), ("12-hour", "12-hour"), ("24-hour", "24-hour"), ("24-hour-utc", "24-hour, UTC")]},
    {"group": "Interface", "key": "defaultView", "type": "select", "label": "Default view",
     "help": "Show the whole transcript, or only the conversation",
     "options": [("transcript", "Transcript"), ("chat", "Chat")]},
    dict(_ON, **_MOVED, group="Interface", key="autoScrollEnabled", label="Auto-scroll", help="Follow the output as it arrives"),
    dict(_ON, **_GLOBAL, group="Interface", key="prStatusFooterEnabled", label="Show PR status footer",
         help="The status of the branch's pull request under the prompt"),
    # editor and files
    {"group": "Editor and files", "key": "editorMode", "type": "select", "default": "normal", "label": "Editor mode",
     "legacy_global": True, "help": "Key bindings for the prompt input", "options": [("normal", "Normal"), ("vim", "Vim")]},
    dict(_ON, **_GLOBAL, also_settings=True, group="Editor and files", key="respectGitignore", label="Respect .gitignore in file picker",
         help="Files ignored by git are left out of @ mentions"),
    dict(_OFF, **_GLOBAL, group="Editor and files", key="copyFullResponse", label="Skip the /copy picker",
         help="/copy copies the whole last reply at once"),
    dict(_ON, **_GLOBAL, group="Editor and files", key="copyOnSelect", label="Copy on select",
         help="Selecting text with the mouse copies it"),
    dict(_OFF, **_GLOBAL, group="Editor and files", key="externalEditorContext", label="Show last response in external editor",
         help="Ctrl+G opens the prompt with Claude's last reply above it"),
    {"group": "Editor and files", "key": "diffTool", "type": "select", "default": "auto", "label": "Diff tool", "file": "global",
     "help": "Where proposed edits are shown", "options": [("auto", "Auto (the IDE when connected)"), ("terminal", "Terminal")]},
    dict(_OFF, **_GLOBAL, group="Editor and files", key="autoConnectIde", label="Auto-connect to IDE (external terminal)",
         help="Connect to a running IDE when Claude Code starts in another terminal"),
    dict(_ON, **_GLOBAL, group="Editor and files", key="autoInstallIdeExtension", label="Auto-install IDE extension",
         help="Install the Claude Code extension in VS Code and JetBrains IDEs"),
    {"group": "Editor and files", "key": "worktree.baseRef", "type": "select", "default": "fresh", "label": "Worktree base ref",
     "help": "Where new worktrees start: the default branch fetched fresh, or the current commit",
     "options": [("fresh", "Fresh default branch"), ("head", "Current commit (HEAD)")]},
    # notifications and updates
    # voice mode (/voice): dictation with the claude.ai sign-in only
    dict(_OFF, group="Voice", key="voice.enabled", label="Voice mode",
         help="Dictate prompts by voice, as with /voice (claude.ai sign-in only)"),
    {"group": "Voice", "key": "voice.mode", "type": "select", "default": "hold", "label": "How to talk",
     "help": "Hold the key while you talk, or tap once to start and again to stop and send",
     "options": [("hold", "Hold to talk"), ("tap", "Tap to start and stop")]},
    dict(_OFF, group="Voice", key="voice.autoSubmit", label="Send on release",
         help="Send the prompt when you release the key (Hold to talk only)"),
    {"group": "Notifications and updates", "key": "preferredNotifChannel", "type": "select", "default": "auto", "label": "Notifications",
     "legacy_global": True, "help": "How Claude Code tells you it needs you",
     "options": [("auto", "Auto"), ("iterm2", "iTerm2"), ("terminal_bell", "Terminal bell"),
                 ("iterm2_with_bell", "iTerm2 with bell"), ("kitty", "Kitty"), ("ghostty", "Ghostty"),
                 ("notifications_disabled", "Off")]},
    {"group": "Notifications and updates", "key": "autoUpdatesChannel", "type": "select", "default": "latest", "label": "Auto-update channel",
     "help": "Latest releases, or the stable ones that have been out for a while",
     "options": [("latest", "Latest"), ("stable", "Stable")]},
    # the sandbox of Claude's shell commands (/sandbox). A "list" is edited one entry per line;
    # "objects" entries (sandbox.filesystem.ask takes some, with a path) are kept as they are.
    dict(_OFF, group="Sandbox", key="sandbox.enabled", label="Sandbox shell commands",
         help="Limits what Claude's commands can write and connect to: a safety net against mistakes, not a security boundary"),
    dict(_OFF, group="Sandbox", key="sandbox.autoAllowBashIfSandboxed", label="Allow sandboxed commands without asking",
         help="Most commands that run in the sandbox skip the permission prompt"),
    dict(_ON, group="Sandbox", key="sandbox.allowUnsandboxedCommands", label="Let Claude retry outside the sandbox",
         help="After the sandbox blocks a command; off is strict mode"),
    dict(_OFF, group="Sandbox", key="sandbox.failIfUnavailable", label="Refuse to start without the sandbox",
         help="Otherwise, where the sandbox cannot start, commands run without it"),
    {"group": "Sandbox", "key": "sandbox.excludedCommands", "type": "list", "label": "Commands outside the sandbox",
     "help": "One per line; without a * only that exact command", "placeholder": "docker *"},
    {"group": "Sandbox", "key": "sandbox.filesystem.ask", "type": "list", "objects": True, "label": "Ask before using",
     "help": "Folders and files a command can use only after you allow them (Claude Code 2.1.354 or later)",
     "placeholder": "~/Documents"},
    {"group": "Sandbox", "key": "sandbox.filesystem.allowWrite", "type": "list", "label": "Can also write to",
     "help": "Besides the project and the temporary folder", "placeholder": "~/.kube"},
    {"group": "Sandbox", "key": "sandbox.filesystem.denyWrite", "type": "list", "label": "Never write to",
     "help": "Even inside a folder it can write to", "placeholder": "/usr/local/bin"},
    {"group": "Sandbox", "key": "sandbox.filesystem.denyRead", "type": "list", "label": "Never read",
     "help": "Besides the credentials Claude Code already hides, such as ~/.ssh", "placeholder": "~/Private"},
    {"group": "Sandbox", "key": "sandbox.filesystem.allowRead", "type": "list", "label": "Can read anyway",
     "help": "Exceptions inside a folder that is never read", "placeholder": "~/Private/public"},
    {"group": "Sandbox", "key": "sandbox.network.allowedDomains", "type": "list", "label": "Domains it can reach",
     "help": "Without asking; *.example.com for the subdomains", "placeholder": "registry.npmjs.org"},
    {"group": "Sandbox", "key": "sandbox.network.deniedDomains", "type": "list", "label": "Domains it never reaches",
     "help": "Even when the list above allows them", "placeholder": "*.example.com"},
    dict(_OFF, group="Sandbox", key="sandbox.network.strictAllowlist", label="Block every other domain",
         help="Instead of asking about domains that are not in the list"),
    # commits and pull requests: a switch. Off is an empty text, which Claude Code reads as
    # "no attribution"; on is the key's absence, its own attribution. A custom text counts as on and is kept.
    {"group": "Commits and pull requests", "key": "attribution.commit", "type": "bool", "default": True, "off_value": "",
     "label": "Commit attribution", "help": "Claude adds itself to its commits (Co-Authored-By)"},
    {"group": "Commits and pull requests", "key": "attribution.pr", "type": "bool", "default": True, "off_value": "",
     "label": "Pull request attribution", "help": "Claude mentions itself in the pull requests it opens"},
    {"group": "Commits and pull requests", "key": "includeCoAuthoredBy", "type": "bool", "label": "Co-authored-by in commits",
     "deprecated": True, "only_if_set": True,
     "help": "Replaced by Commit attribution and Pull request attribution: remove it with ×"},
    # storage and hooks: not in /config
    {"group": "Storage and hooks", "key": "cleanupPeriodDays", "type": "number", "default": 30,
     "label": "Keep conversations for (days)",
     "help": "Claude Code deletes conversations older than this when it starts; 30 when empty"},
    dict(_OFF, group="Storage and hooks", key="disableAllHooks", label="Turn off all hooks", drop_default=True,
         help="Hooks from settings files and plugins, and the status line, stop running"),
]
FIELD_BY_KEY = {fd["key"]: fd for fd in SETTING_FIELDS}
GLOBAL_FIELDS = {"autoUpdates": "bool"}  # the only .claude.json keys the app edits


def custom_styles(prof):
    """Custom output styles: .md files in <profile>/output-styles, name from frontmatter."""
    out = []
    for f in sorted(glob.glob(os.path.join(prof["dir_abs"], "output-styles", "*.md"))):
        try:
            meta = parse_memory(open(f).read())
        except OSError:
            continue
        name = meta.get("name") or os.path.basename(f)[:-3]
        desc = meta.get("description") or "No description"
        out.append((name, name, f"{desc} · output-styles/{os.path.basename(f)}", "Custom"))
    return out


def field_options(fd, prof, current):
    opts = fd.get("options")
    if opts is None:
        return None
    if opts == "styles":
        opts = [o + ("Built-in",) for o in BUILTIN_STYLES] + custom_styles(prof)
        if current == "default":
            opts.insert(0, ("default", "Default", "Claude Code's standard behavior, same as no value", "Built-in"))
    opts = [tuple(o) + (None,) * (4 - len(o)) for o in opts]  # (value, label, description, group)
    if isinstance(current, str) and current not in [o[0] for o in opts]:
        opts.append((current, f"{current} (current value)", "Not a known style: kept so it is not lost", None))
    return [{"value": v, "label": l, "desc": d, "group": g} for v, l, d, g in opts]


def get_key(data, key):
    """(found, value) of a key in settings data; "a.b" is key b inside the object a."""
    for part in key.split("."):
        if not isinstance(data, dict) or part not in data:
            return False, None
        data = data[part]
    return True, data


def set_key(data, key, value):
    *parents, last = key.split(".")
    for part in parents:
        if not isinstance(data.setdefault(part, {}), dict):
            raise ApiError(f"“{part}” is not an object in the settings: fix it in the advanced editor")
        data = data[part]
    data[last] = value


def pop_key(data, key):
    """Remove a key, and the objects that it leaves empty."""
    *parents, last = key.split(".")
    if parents:
        found, inner = get_key(data, ".".join(parents))
        if found and isinstance(inner, dict):
            inner.pop(last, None)
            if not inner:
                pop_key(data, ".".join(parents))
    else:
        data.pop(last, None)


def fields_for(profs):
    """The fields to show: a deprecated one only while some profile still has it."""
    return [fd for fd in SETTING_FIELDS
            if not fd.get("only_if_set") or any(effective(p, fd["key"])[1] for p in profs)]


def settings_files(prof):
    d = prof["dir_abs"]
    return {"settings": os.path.join(d, "settings.json"),
            "local": os.path.join(d, "settings.local.json"),
            "claude_md": os.path.join(d, "CLAUDE.md")}


def global_config(prof):
    """The profile's .claude.json, or {} when it is missing or unreadable."""
    data = read_json(prof["config_abs"], {})
    return data if isinstance(data, dict) else {}


def home_file(fd):
    """Where a field is written when no file has it yet."""
    return "global" if fd and fd.get("file") == "global" else "settings"


def in_global(fd):
    """Whether .claude.json can hold a field's value: its own file, or its old one."""
    return bool(fd) and (home_file(fd) == "global" or bool(fd.get("legacy_global")))


def effective(prof, key):
    """Value in use and the file it comes from: settings.local.json wins over settings.json;
    the keys /config keeps in .claude.json, and old values of those it moved out, are read
    there ("global")."""
    fd = FIELD_BY_KEY.get(key)
    if home_file(fd) == "settings" or fd.get("also_settings"):
        f = settings_files(prof)
        for which in ("local", "settings"):
            found, value = get_key(load_settings(f[which])[0], key)
            if found:
                return value, which
    if in_global(fd):
        found, value = get_key(global_config(prof), key)
        if found:
            return value, "global"
    return None, None


def write_places(prof, key, value):
    """The files a save of one profile writes: where the value lives, or the key's own file.
    A key moved out of .claude.json is never written there again; back to the default, the
    old value goes too, or it would count again."""
    fd, src = FIELD_BY_KEY.get(key), effective(prof, key)[1]
    if fd and fd.get("legacy_global"):
        if value is None:
            old = src != "global" and get_key(global_config(prof), key)[0]
            return [src or "settings"] + (["global"] if old else [])
        return ["settings" if src == "global" else src or "settings"]
    return [src or home_file(fd)]


def field_path(prof, which):
    return prof["config_abs"] if which == "global" else settings_files(prof)[which]


def file_error(prof, which):
    """Why a file cannot be edited, or None."""
    path = field_path(prof, which)
    if which == "global":
        return None if not os.path.exists(path) or isinstance(read_json(path), dict) else "invalid JSON"
    return load_settings(path)[1]


def write_field(prof, which, key, value, bk):
    """Set (or, with None, remove) a key in one of the profile's files, inside an open backup."""
    if which != "global":
        data, _ = load_settings(settings_files(prof)[which])
        pop_key(data, key) if value is None else set_key(data, key, value)
        return save_settings_file(prof, which, data, bk)
    path = prof["config_abs"]
    if file_error(prof, "global"):
        raise ApiError(f"{pretty(path)} cannot be read: it is not valid JSON")
    data = read_json(path, {})
    pop_key(data, key) if value is None else set_key(data, key, value)
    bk.copy(path, "claude.json")
    write_json(path, data)


def get_settings(pid):
    prof = profile(pid)
    f = settings_files(prof)
    files = {}
    for k in ("settings", "local"):
        _, err = load_settings(f[k])
        files[k] = {"path": pretty(f[k]), "exists": os.path.exists(f[k]), "shared": os.path.islink(f[k]),
                    "error": err, "raw": open(f[k]).read() if os.path.exists(f[k]) else "{}\n"}
    all_profs = profiles()
    others = [p for p in all_profs if p["id"] != pid]
    fields = []
    for fd in fields_for(all_profs):
        val, src = effective(prof, fd["key"])
        seen = {v for v in [effective(o, fd["key"])[0] for o in all_profs] if isinstance(v, str)}
        fields.append(dict({k: v for k, v in fd.items() if k != "options"}, value=val, source=src,
                           options=field_options(fd, prof, val),
                           suggest=sorted(set(fd.get("suggest", [])) | seen),
                           others=[{"id": o["id"], "label": o["label"], "value": effective(o, fd["key"])[0]}
                                   for o in others]))
    sett, _ = load_settings(f["settings"])
    local, _ = load_settings(f["local"])
    perms = sett.get("permissions") or {}
    cfg = read_json(prof["config_abs"], {}) or {}
    md = f["claude_md"]
    return {
        "files": files, "fields": fields, "schema_version": SCHEMA_VERSION,
        "permissions": {k: perms.get(k, []) for k in ("allow", "ask", "deny")},
        "permissions_local": {k: (local.get("permissions") or {}).get(k, []) for k in ("allow", "ask", "deny")},
        "claude_md": {"path": pretty(md), "exists": os.path.exists(md), "shared": os.path.islink(md),
                      "content": open(md).read() if os.path.exists(md) else ""},
        "global": {"path": pretty(prof["config_abs"]),
                   "autoUpdates": cfg.get("autoUpdates"),
                   "info": {"Account": (cfg.get("oauthAccount") or {}).get("emailAddress", ""),
                            "Install method": cfg.get("installMethod", ""),
                            "Startups": cfg.get("numStartups", ""),
                            "Local MCP servers": len(cfg.get("mcpServers") or {})}},
    }


def save_settings_file(prof, which, data, bk):
    path = settings_files(prof)[which]
    _, err = load_settings(path)
    if err:
        raise ApiError(f"{os.path.basename(path)} has an error ({err}): fix it in the advanced editor")
    bk.copy(path, os.path.basename(path))
    write_json(path, data)


def shared_note(path):
    return " (shared file: applies to the other profiles too)" if os.path.islink(path) else ""


def setting_field(key):
    fd = next((x for x in SETTING_FIELDS if x["key"] == key), None)
    if not fd:
        raise ApiError("This setting is not managed here: use the advanced editor")
    return fd


def check_list(fd, value):
    """A list setting: one text per entry, without blanks and repeats (None when none is left).
    Where Claude Code also takes objects with a path, those pass as they are."""
    if not isinstance(value, list):
        raise ApiError("Invalid value: expected a list")
    out = []
    for item in value:
        if isinstance(item, str) and "\n" not in item:
            item = item.strip()
        elif not (fd.get("objects") and isinstance(item, dict) and isinstance(item.get("path"), str)):
            raise ApiError(f"Invalid entry in {fd['label'].lower()}: write one per line")
        if item and item not in out:
            out.append(item)
    return out or None


def check_setting_value(fd, prof, value):
    """The value to write (None removes the setting), checked against the field's type."""
    if value is None:
        return None
    if "off_value" in fd:  # a switch: true is the default, false the "off" text; a custom text is kept
        if isinstance(value, str):
            return value.strip() or fd["off_value"]
        if not isinstance(value, bool):
            raise ApiError("Invalid value: expected true or false")
        return None if value else fd["off_value"]
    if fd["type"] == "bool" and not isinstance(value, bool):
        raise ApiError("Invalid value: expected true or false")
    if fd["type"] == "number":
        if not isinstance(value, int) or isinstance(value, bool) or value < 1:
            raise ApiError("Invalid value: expected a whole number greater than zero")
    if fd["type"] == "list":
        value = check_list(fd, value)
    if fd["type"] == "text":
        value = str(value).strip() or None
    if fd.get("drop_default") and value == fd.get("default"):
        return None  # as /config does: the default is the key's absence
    if fd["type"] == "select":
        allowed = [o["value"] for o in field_options(fd, prof, effective(prof, fd["key"])[0])]
        if value not in allowed:
            raise ApiError(f"Invalid value for {fd['label'].lower()}: pick one of the options")
    return value


def op_setting(pid, key, value):
    prof = profile(pid)
    fd = setting_field(key)
    value = check_setting_value(fd, prof, value)
    places = write_places(prof, key, value)
    path = field_path(prof, places[0])
    bk = Backup("setting", f"{fd['label']} of {prof['label']}")
    for which in places:
        write_field(prof, which, key, value, bk)
    if value is None:
        msg = f"{fd['label']}: back to the default."
    else:
        msg = f"Saved in {os.path.basename(path)}: {fd['label'].lower()} = {show_value(fd, prof, value)}{shared_note(path)}."
    bk.note(f"{key} = {json.dumps(value, ensure_ascii=False)} in {place_names(prof, places)}")
    return {"message": msg, "backup": bk.close()}


def place_names(prof, places):
    return ", ".join(os.path.basename(field_path(prof, w)) for w in places)


def op_settings_many(pid, values):
    """Save several fields of one profile at once: all are checked first, then written
    in one backup. Each goes where its value lives, as with a single save."""
    prof = profile(pid)
    if not isinstance(values, dict) or not values:
        raise ApiError("Nothing to save")
    checked = [(setting_field(k), check_setting_value(setting_field(k), prof, v)) for k, v in values.items()]
    bk = Backup("settings", f"{len(checked)} setting{'s' if len(checked) != 1 else ''} of {prof['label']}")
    shown = []
    for fd, value in checked:
        places = write_places(prof, fd["key"], value)
        for which in places:
            write_field(prof, which, fd["key"], value, bk)
        bk.note(f"{fd['key']} = {json.dumps(value, ensure_ascii=False)} in {place_names(prof, places)}")
        shown.append(f"{fd['label'].lower()} = {show_value(fd, prof, value)}")
    return {"message": f"Saved {len(checked)} setting{'s' if len(checked) != 1 else ''}: " + "; ".join(shown) + ".",
            "backup": bk.close()}


# Apply to all profiles: one operation, one backup for every profile it changes. The plan
# says which profiles change and which are skipped, with the reason; the UI shows it first.
def show_value(fd, prof, value):
    if value is None:
        return "the default"
    if "off_value" in fd:
        return "off" if value == fd["off_value"] else "custom text"
    if value == "":
        return "none"
    if isinstance(value, bool):
        return "on" if value else "off"
    if isinstance(value, list):
        return f"{len(value)} entr{'y' if len(value) == 1 else 'ies'}"
    opt = next((o for o in field_options(fd, prof, value) or [] if o["value"] == value), None)
    return opt["label"] if opt else json.dumps(value, ensure_ascii=False)


def setting_targets(prof, key, value):
    """The files of a profile to write so that its value of key becomes value: where the
    value lives, or every file that has it when the value goes back to the default."""
    f, fd = settings_files(prof), FIELD_BY_KEY.get(key)
    if value is None:
        found = [w for w in ("local", "settings") if get_key(load_settings(f[w])[0], key)[0]]
        if in_global(fd) and get_key(global_config(prof), key)[0]:
            found.append("global")
        return found
    return write_places(prof, key, value)


def no_targets(plan):
    return ApiError("No profile to change: " + "; ".join(f"{s['label']}: {s['reason']}" for s in plan["skip"]))


def plan_message(what, plan):
    n = len(plan["apply"])
    msg = f"{what} in {n} profile{'s' if n != 1 else ''}"
    return msg + (f", {len(plan['skip'])} skipped." if plan["skip"] else ".")


def setting_all_plan(pid, key):
    """Which profiles applying a profile's value of a setting to every other profile
    changes, and which it skips, with the reason. Changes nothing."""
    prof = profile(pid)
    fd = setting_field(key)
    value, _ = effective(prof, key)
    try:  # the type only: whether an option exists is checked in each profile
        if "off_value" not in fd:  # a switch stored as text: its stored value is copied as it is
            value = check_setting_value(dict(fd, type="text" if fd["type"] == "select" else fd["type"]), prof, value)
    except ApiError:
        raise ApiError(f"The value in {prof['label']} is not valid: fix it there first")
    apply, skip = [], []
    written = {}  # real file → the profile it is written for: a shared file is written once
    for o in profiles():
        if o["id"] == pid:
            continue
        if skip_missing(o, skip):
            continue
        cur, _ = effective(o, key)
        targets = setting_targets(o, key, value)
        paths = [field_path(o, w) for w in targets]
        errs = [os.path.basename(field_path(o, w)) for w in targets if file_error(o, w)]
        shared = next((written[os.path.realpath(p)] for p in paths if os.path.realpath(p) in written), None)
        if json.dumps(cur) == json.dumps(value):
            reason = f"already {show_value(fd, o, value)}"
        elif errs:
            reason = f"{errs[0]} has an error: fix it in the advanced editor"
        elif fd["type"] == "select" and value is not None and \
                value not in [x["value"] for x in field_options(fd, o, cur)]:
            reason = f"{value} is not available in this profile"
        elif shared:
            reason = f"shares {os.path.basename(paths[0])} with {shared}"
        else:
            for p in paths:
                written[os.path.realpath(p)] = o["label"]
            apply.append({"id": o["id"], "label": o["label"],
                          "detail": f"{show_value(fd, o, cur)} → {show_value(fd, o, value)} in "
                                    + ", ".join(os.path.basename(p) for p in paths)})
            continue
        skip.append({"id": o["id"], "label": o["label"], "reason": reason})
    return {"key": key, "label": fd["label"], "value": value, "shown": show_value(fd, prof, value),
            "from": prof["label"], "apply": apply, "skip": skip}


def op_setting_all(pid, key):
    plan = setting_all_plan(pid, key)
    if not plan["apply"]:
        raise no_targets(plan)
    value = plan["value"]
    bk = Backup("setting-all", f"{plan['label']} = {plan['shown']} in every profile")
    for t in plan["apply"]:
        o = profile(t["id"])
        for which in setting_targets(o, key, value):
            write_field(o, which, key, value, bk)
        bk.note(f"{o['label']}: {t['detail']}")
    for s in plan["skip"]:
        bk.note(f"skipped {s['label']}: {s['reason']}")
    return {"message": plan_message(f"{plan['label']} set to {plan['shown']}", plan), "backup": bk.close()}


PERMISSION_LISTS = ("allow", "ask", "deny")


def permission_all_plan(kind, rule):
    """Which profiles adding a permission rule to every profile changes, and which it skips."""
    if kind not in PERMISSION_LISTS:
        raise ApiError("Pick allow, ask or deny")
    rule = rule.strip() if isinstance(rule, str) else ""
    if not rule or "\n" in rule:
        raise ApiError("Write one rule, e.g. Bash(npm run test:*)")
    apply, skip = [], []
    written = {}
    for o in profiles():
        if skip_missing(o, skip):
            continue
        path = settings_files(o)["settings"]
        data, err = load_settings(path)
        perms = data.get("permissions") if isinstance(data.get("permissions"), dict) else {}
        real = os.path.realpath(path)
        if rule in (perms.get(kind) or []):
            reason = f"already in {kind}"
        elif err:
            reason = "settings.json has an error: fix it in the advanced editor"
        elif real in written:
            reason = f"shares settings.json with {written[real]}"
        else:
            written[real] = o["label"]
            also = [k for k in PERMISSION_LISTS if k != kind and rule in (perms.get(k) or [])]
            apply.append({"id": o["id"], "label": o["label"],
                          "detail": f"added to {kind} in settings.json"
                                    + (f" (also in {', '.join(also)}: deny wins over ask, ask over allow)" if also else "")})
            continue
        skip.append({"id": o["id"], "label": o["label"], "reason": reason})
    return {"list": kind, "rule": rule, "apply": apply, "skip": skip}


def op_permission_all(kind, rule):
    plan = permission_all_plan(kind, rule)
    if not plan["apply"]:
        raise no_targets(plan)
    bk = Backup("permission-all", f"Permission {kind} {plan['rule']} in every profile")
    for t in plan["apply"]:
        o = profile(t["id"])
        data, _ = load_settings(settings_files(o)["settings"])
        perms = dict(data.get("permissions") if isinstance(data.get("permissions"), dict) else {})
        perms[kind] = list(perms.get(kind) or []) + [plan["rule"]]
        data["permissions"] = perms
        save_settings_file(o, "settings", data, bk)
        bk.note(f"{o['label']}: {t['detail']}")
    for s in plan["skip"]:
        bk.note(f"skipped {s['label']}: {s['reason']}")
    return {"message": plan_message(f"{plan['rule']} added to {kind}", plan), "backup": bk.close()}


def op_permissions(pid, rules):
    prof = profile(pid)
    clean = {}
    for k in ("allow", "ask", "deny"):
        items = rules.get(k) or []
        if not isinstance(items, list) or not all(isinstance(x, str) for x in items):
            raise ApiError("Invalid permissions format")
        clean[k] = [x.strip() for x in items if x.strip()]
    f = settings_files(prof)
    data, _ = load_settings(f["settings"])
    perms = dict(data.get("permissions") or {})  # keeps defaultMode and other keys
    for k, v in clean.items():
        if v:
            perms[k] = v
        else:
            perms.pop(k, None)
    if perms:
        data["permissions"] = perms
    else:
        data.pop("permissions", None)
    bk = Backup("permissions", f"Permissions of {prof['label']}")
    save_settings_file(prof, "settings", data, bk)
    bk.note(", ".join(f"{k}: {len(v)}" for k, v in clean.items()))
    return {"message": "Permissions saved: " + ", ".join(f"{len(v)} {k}" for k, v in clean.items())
                       + shared_note(f["settings"]) + ".", "backup": bk.close()}


def op_settings_raw(pid, which, content):
    if which not in ("settings", "local"):
        raise ApiError("Invalid file")
    prof = profile(pid)
    try:
        data = json.loads(content)
    except ValueError as e:
        raise ApiError(f"Invalid JSON at line {getattr(e, 'lineno', '?')}: {getattr(e, 'msg', e)}")
    if not isinstance(data, dict):
        raise ApiError("The file must contain a JSON object: { … }")
    path = settings_files(prof)[which]
    bk = Backup("settings-advanced", f"{os.path.basename(path)} of {prof['label']}")
    bk.copy(path, os.path.basename(path))
    write_json(path, data)
    return {"message": f"{os.path.basename(path)} saved{shared_note(path)}.", "backup": bk.close()}


def op_claude_md(pid, content):
    prof = profile(pid)
    path = settings_files(prof)["claude_md"]
    bk = Backup("claude-md", f"CLAUDE.md of {prof['label']}")
    bk.copy(path, "CLAUDE.md")
    write_text(path, content if content.endswith("\n") or not content else content + "\n")
    return {"message": "CLAUDE.md saved" + shared_note(path) + ". It applies from the next Claude Code session.",
            "backup": bk.close()}


def op_global(pid, key, value):
    if GLOBAL_FIELDS.get(key) != "bool" or not isinstance(value, bool):
        raise ApiError("This global setting cannot be changed here")
    prof = profile(pid)
    cfg = read_json(prof["config_abs"])
    if cfg is None:
        raise ApiError(f"{pretty(prof['config_abs'])} cannot be read")
    bk = Backup("global-setting", f"{key} of {prof['label']}")
    bk.copy(prof["config_abs"], "claude.json")
    cfg[key] = value
    write_json(prof["config_abs"], cfg)
    return {"message": f"{key}: {'on' if value else 'off'}.", "backup": bk.close()}
