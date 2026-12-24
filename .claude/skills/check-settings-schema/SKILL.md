---
name: check-settings-schema
description: Check the settings, slash commands and hook events cc-profiles knows (SETTING_FIELDS, BUILTIN_COMMANDS, HOOK_EVENTS) against Claude Code's documentation, report what changed and update them. Use after a Claude Code update, or when asked whether the settings options are still current.
---
# Check the settings, commands and hook events

`SETTING_FIELDS` (`src/cc_profiles/settings.py`), `BUILTIN_COMMANDS` and `BUILTIN_SKILLS` (`slashcommands.py`) and `HOOK_EVENTS` (`hooks.py`) follow Claude Code's documentation. `SCHEMA_VERSION`, `BUILTIN_COMMANDS_VERSION` and `HOOKS_SCHEMA_VERSION` record the version they were last checked against. The Claude Code binary is no source any more: it ships compiled.

## 1. Run the script

```sh
.venv/bin/python scripts/check_settings_schema.py
```

It downloads the settings reference, the commands page, the hooks page and the changelog from code.claude.com and GitHub, and prints a Markdown report. Exit code: 0 no differences, 1 differences, 2 a page could not be read or changed its layout (then update the parser, `parse_*`). The same script runs every week in CI (`.github/workflows/claude-code-schema.yml`) and opens an issue on 1 and 2.

To work offline, or on an older copy, save the four pages (`SOURCES`) in a folder and pass `--docs <folder>`.

## 2. Read the entry of each difference

Open the entry in the page before changing anything: it says the type, the scope, the default, the version it needs, and whether the key is deprecated.

| The report says | What to do |
|---|---|
| new values, values no longer listed | update `options`; a value left out on purpose goes in `LEFT_OUT` |
| moved to settings.json | replace `_GLOBAL` with `_MOVED` (`legacy_global`), so an old value in `.claude.json` is still read. If the entry says `/config` still writes `.claude.json`, keep `_GLOBAL`, add `also_settings` and list the key in `WRITTEN_IN_GLOBAL` |
| type changed | change the field's `type` |
| missing from the settings reference | removed or renamed: do not delete the field without asking |
| new setting of the /config panel | add a field, or list it in `CONFIG_LEFT_OUT` |
| new command or skill | add it with a short description, or list it in `COMMANDS_LEFT_OUT` / `SKILLS_LEFT_OUT` when it is for one kind of account or setup only |
| new event | add it to `HOOK_EVENTS` with a description, and its matchers to `MATCHERS` |

The script does not cover these; compare them by hand with their page: the subagent fields (`agents.py`, [sub-agents](https://code.claude.com/docs/en/sub-agents)), the keyboard shortcut contexts (`keybindings.py`, [keybindings](https://code.claude.com/docs/en/keybindings)), the states of `skillOverrides` (`extensions.py`), and the prices (`usage.py`, `PRICES_CHECKED`).

## 3. Report

List what changed, then ask before editing, unless the user asked you to update.

## 4. Update

- Give new values a short label in sentence case (see DESIGN.md). Never drop the user's current value: `field_options()` already keeps a current value that is not in the list, so removing an option from the list is safe.
- Set the version constants to the checked version, and the same version in README.md (section *Limitations*).
- Run `.venv/bin/python -m pytest -n auto`.
- If a dropdown changed, look at it on the `/sandbox` skill's fake home before calling it done.
