# Changelog

All notable changes to this project are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.9.7] - 2026-12-27

### Changed
- Smart Routing rules: a `^` before a word matches only a title that starts with it (`^find`).
- The plugin's icon shows the two c of the name, one behind the other like the two mascots, in place of the mascot: the Claude plugin directory took the mascot for Claude's logo.

### Fixed
- Smart Routing sent tasks that write code to the model for simple ones because of one word: "Implement search feature", "Refactor list view", "Fix crash in document parser". The words of the File exploration rule now count only at the start of the title, and a rule for simple tasks no longer matches in the instructions. Saved rules you did not change get the new words.
- Smart Routing lowered the difficulty Claude had picked because the instructions said "run the lint", "same format" or "do not modify files": a feature could go to Haiku, a security review to Sonnet.

## [0.9.6] - 2026-12-25

### Added
- **Smart Routing**, in the new Routing tab: each task Claude gives to an agent runs on the cheapest model that fits it, and goes one model up when the agent could not complete it. Three modes (Economy, Balanced, Performance), a model and an effort per difficulty, rules you can add, edit and reorder, excluded models, settings for every profile or for one. Off until you turn it on; the model of the conversation itself never changes, because no hook can change it.
- Smart Routing analytics, kept only on this computer: tasks, models, escalations and tokens as measured, and the saving as an estimate, with its baseline.
- **Local model**, in the Routing tab: with Ollama or LM Studio, Claude can give read-only tasks (searches, summaries) to a model on this computer, which uses none of the plan; what it cannot do goes to an agent. The tasks run in Claude Code, Codex or Qwen Code. `claude-local` starts a whole session on it. The server must be on this computer, and your sign-in is never sent to it. **Check** says whether the model uses tools and how much context it really has.
- `cc-profiles route "<task>"` prints the model Smart Routing would give a task, and why.

### Changed
- The tabs sit a little closer together, so all fifteen fit in one row on a wide window.

## [0.9.5] - 2026-12-24

### Added
- Memories: how long `MEMORY.md` is, and a warning when Claude Code does not load all of it (it reads the first 200 lines or 25 KB), with the memories left out. The project list marks it **index too long**, and Health reports it.
- Memories: **Fix index…** removes the lines of `MEMORY.md` that list files that do not exist and adds the memories it does not list, in one step with its backup.
- Settings → **Sandbox**: Claude Code's sandbox for shell commands, per profile: on or off, what happens when it blocks a command, the folders to ask about, allow or block, and the domains it can reach. Lists are edited one entry per line, and can be copied to another profile or to all like any other setting.
- Compare: hooks, slash commands, keyboard shortcuts and the status line of the two profiles, each with a button to copy it to the other one.
- Messages at the bottom right have a bar along the bottom that fills until they close. It stops while the pointer is on the message.

### Changed
- Plugins: mods have their own section, **Mods**, below the plugins.
- Commands: the commands and skills built into Claude Code come from its documentation (2.1.358), with the new ones (`/changelog`, `/deep-research`, `/notifications`, `/ship`, `/slides`, `/steward`, `/whiteboard`…) and what each one takes. Claude Code no longer ships readable code, so the list could not be read from the installed version any more and had stopped at 2.1.326.
- Hooks: the new events `Interrupt` and `PreSkillShellCommand`. Agents: the effort **Extra high**. Keyboard shortcuts: the context `PermissionPrompt`.

### Fixed
- Settings: nine settings that Claude Code moved from `.claude.json` to `settings.json` (Theme, Editor mode, Verbose output, Auto-compact, Rewind code, Notifications, Terminal progress bar, Show turn duration, Auto-scroll) are read and saved there. cc-profiles showed some of them as default when they were set, and a change saved in `.claude.json` was ignored when `settings.json` had the key too. A value left in `.claude.json` by an older version is still shown.
- Compare: a setting kept in `.claude.json` showed "undefined" as its file.
- Usage: Opus 5.6, Sonnet 5.5 and 5.6, Haiku 5.5 and Fable 5.2 have their own list prices. Opus 5.6 counted 25 % too much, cached reads on Sonnet 5.5 twice their price, and Haiku 5.5 as Haiku 3.

## [0.9.4] - 2026-12-09

### Changed
- About → **Theme** is a menu with a preview of each theme in its own colors (System shows Light and Dark side by side) and a check on the current one, instead of three buttons. The selects next to it are now as tall.

## [0.9.3] - 2026-12-09

### Changed
- Remote machines: each computer that reaches the same machine gets a tmux session of its own there, named after it (`claude-macbook-pro`), so two computers work side by side instead of sharing one screen. The commands already added are updated at start; the session they shared goes to the first computer that connects again, with its conversation, unless someone is in it.

### Fixed
- Remote machines: a computer whose login shell is fish now starts Claude Code, and **Check** says when the shell there could not run instead of answering that all is well.

## [0.9.2] - 2026-12-09

### Fixed
- About → Automatic export: **Export now** could show the results of the export before it for a moment, when the new one finished just as the page asked for its progress.

## [0.9.1] - 2026-12-07

### Added
- Skills: turn a skill on or off in one profile. The menu above a skill's editor offers **On**, **On, listed by name only**, **Only when you type /name** and **Off** (Claude Code's `skillOverrides`, in the profile's settings), so a skill shared by two profiles can be on in one and off in the other. The cards show the skills that are not simply on.
- Profiles → **Remote machines**: Claude Code on another computer through ssh, as if you were sitting there. In **New profile**, pick **On another computer (SSH)** and a host from `~/.ssh/config`: cc-profiles adds a command, like `claude-station`, that starts Claude Code there, inside tmux when it is installed, so a dropped connection leaves the session running. **Check** says whether the computer answers and has Claude Code and tmux; **Open in terminal** opens it in a new window. A second command, like `claude-station-paste`, sends the image you copied (or the files you name) to that computer and puts its path there in the clipboard, since a pasted image would not get there. When the connection fails, the command gives up after 10 seconds and says what to check. Your sign-in, projects and settings are never copied to or from the other computer.
- Profiles → GitHub: an **SSH key** for each profile. Pick one of the keys in `~/.ssh` and `git` in that profile's Claude Code sessions uses it for SSH remotes (`git@github.com:…`), and only it, so a work profile pushes with the work key. It is set as `GIT_SSH_COMMAND` in the profile's settings; no key is read or copied.

## [0.9.0] - 2026-12-07

### Fixed
- Sharing an item that another profile uses through a link (for example Work's skills pointing to Client's) is refused, and Share everything skips it, instead of leaving that profile reaching a third one through a chain of links.
- A project folder that a move or merge leaves empty goes into the backup, so Restore brings it back even if it was empty before.
- The `u` key undoes the last operation while its message is on screen, so Undo no longer needs the mouse or a long trip with Tab.
- On a phone, "session open" and the other pills of a profile card go to a second line instead of touching the card's edge.
- Importing a profile, a template or an automatic export can no longer write outside the new profile's folder: a crafted archive with an empty path segment (`profile//Users/…`) could overwrite any file in your home. Every entry is now checked twice.
- A Console API key (`primaryApiKey`) is no longer copied into new profiles, exports (the automatic ones on iCloud Drive included) or imports, like the login already was.
- A new profile copied from one whose `.claude.json` or plugin files are links made outside cc-profiles no longer writes through those links into the original profile's files.
- A profile's name can no longer hold line breaks or control characters, which would end up in its launcher and terminal scripts. The import dialog says that a profile's hooks, MCP servers and status line run commands on this computer.
- Mac app: the window can be moved again by dragging the strip at its top, and a double click there zooms or minimizes it as set in System Settings. While a dialog or the About panel is open, a click on that strip closes it, as elsewhere.
- Mac app: the **System** theme follows macOS's appearance, and the window no longer flashes the old dark color while the page loads.
- "Copy to every profile" (skills, subagents, slash commands, hooks, settings, permissions, status line, keyboard shortcuts) skips a profile whose folder was removed outside cc-profiles, instead of recreating its folder or stopping halfway.
- Automatic export: an export that stops on an unexpected error keeps the last one, so the next automatic export is not put off a day or a week, and an automatic export that fails is shown too, not only one started with **Export now**.
- Near the limit: after Undo or a restore, the page warns at the restored **Warn at** without a reload; the profile suggested on one card is updated as soon as another account has room again; two accounts with the same email (personal and a Team organization) no longer get each other's suggestion.
- Usage: the plan limits chart follows **Warn at**, like the Profiles cards, instead of fixed 75 % and 90 %.
- A copy that fails halfway (separating a shared item, a project or a memory, copying a skill) is now removed by Restore.
- Accessibility: switches show the focus ring when reached with the keyboard.
- Accessibility: a dialog opened from another (What's new from the About panel, a confirmation over a dialog) takes Esc and Tab alone: Esc no longer closes both, and Tab no longer gets stuck.
- Accessibility: dialogs with only text (keyboard shortcuts, What's new, restarting) take the focus, so screen readers enter them.
- Accessibility: switches that are off and the borders of text fields and menus have a 3:1 contrast with the card, as WCAG asks of controls.
- Accessibility: confirmations are read by screen readers (a polite live region), and the Usage tables can be scrolled with the keyboard on a phone.

## [0.8.9] - 2026-12-06

### Fixed
- Automatic export: an unexpected error on one profile no longer stops the export of the others, and an error that stops the whole export is shown in the About panel instead of leaving no trace.

## [0.8.8] - 2026-12-06

### Added
- **Near the limit, the profile to go on in**: when a claude.ai account reaches the warning line on a plan limit, its card in the Profiles tab, the message at the bottom of the page and the Mac app's notification and menu name a profile signed in to another account that still has room, with its command and **Copy command**. Nothing switches by itself, and no login is copied between profiles.
- About → cc-profiles settings: **Warn at** sets the warning line (75 to 95 %, 90 by default), and **Then go on in** picks the profile named: **Most left**, **Weekly reset first** (its weekly quota is used before it is lost) or **Profile order**. Kept in `config.json`, so the page and the Mac app agree.

### Fixed
- An export started right after another one could report the previous export's results.

## [0.8.7] - 2026-12-05

### Changed
- **A darker dark theme**: the page, cards, buttons and borders are close to black, with a hint of blue; text fields keep the earlier shade, so they stand apart. In the app, the Mac app's error page, the docs site and the plugin's icon.

### Fixed
- Docs site: tables fill the page width instead of being only as wide as their text; a table wider than a phone screen still scrolls on its own.

## [0.8.6] - 2026-12-05

### Changed
- **A new mascot**: two round blue sprouts with two small leaves on top take the place of the orange creatures, everywhere: the page header and its animations, the loading panels, the favicon, the Mac and Linux app icon, the menu bar icon, the docs site, the README and the plugin's icon. The Claude plugin directory refused the old icon as Claude's logo. Links, focus, primary buttons and switches turn blue with it (contrast measured in both themes).
- **Cool grey backgrounds**: pages, cards, borders and secondary text move from warm greys to cool ones, in the app, the Mac app and the docs site.
- **Violet warnings**: what needs a look (a project in the wrong profile, a plan limit from 75 %, a signed-out account, what a plugin can reach) turns violet instead of orange; **session open** is a grey badge, and the sixth profile colour is cyan instead of amber.

### Added
- **System theme**: About → Theme now offers System next to Dark and Light. It follows macOS's (or the browser's) appearance, and switches with it.

## [0.8.5] - 2026-12-04

### Fixed
- **Claude Code plugin**: the plugin directory's listing linked the logo as the documentation, a guess from the README. The plugin now names the documentation site (`documentationUrl`).

## [0.8.4] - 2026-12-03

### Fixed
- **Claude Code plugin**: the plugin no longer lists install commands, which the plugin directory refuses because they install the latest version unchecked. `/cc-profiles:open` and the plugin's description point to the install page instead; `/cc-profiles` keeps the commands.
- **Projects linked through a whole `projects/` folder**: when a profile's `projects/` (or `history.jsonl`) is a link to another profile's, made outside cc-profiles, the two profiles use one folder. The Projects tab no longer reports those projects as "also in…, but belongs to…" and shows "same folder as…" instead. **Move** refuses and names the link. Before, it set every conversation aside in the backup as a clash with itself, and they disappeared from Claude Code until restored. Deleting such a project in one profile is refused (it would go from both). Deleting the profile merges nothing onto itself, and a profile whose folders another links to is not deleted.

## [0.8.3] - 2026-11-22

### Added
- **Linux app**: on Linux with a desktop, cc-profiles adds itself to the applications menu, with its icon, the first time it starts (or with `cc-profiles install-app`, or **Add to applications menu** in About). Clicking it starts cc-profiles if needed and shows the page in a window of its own, through Chrome, Chromium, Edge, Brave or Vivaldi in app mode, else the default browser. `cc-profiles uninstall` removes it.

## [0.8.2] - 2026-11-18

### Added
- **Edit → Folder**: rename a profile's folder (`~/.claude-noa` → `~/.claude-clienti`). The paths Claude Code wrote into its files, its launcher or alias, `config.json` and the links of other profiles into it follow, and the dialog lists them while you type. Refused while a session is open in the profile; log in again with `/login` afterwards. One backup undoes it.

## [0.8.1] - 2026-11-18

### Added
- **Shared projects**: Projects → Manage → **Share with …** lets two profiles use the same folder of a project, so they see the same conversations and memories, live, and `/resume` in one finds those started in the other. Work on one project with two accounts. **Stop sharing** gives a profile its own copy again; moving, relinking and merging are refused while a project is shared.
- **Continue in…** in Conversations: the same conversation, in a terminal, with Claude Code in another profile (another account) and `--resume`, for when one account reaches its limits. It shares the project first if needed, and links the conversation's file snapshots for `/rewind`.
- **Share everything…** in Profiles → Sharing: a profile uses another profile's skills, agents, commands, plugins, `CLAUDE.md` and every project, so only its Claude account differs. The other profile can be the source or any one. What only it has joins the other first. **Also settings.json** shares permissions, hooks, plugins and model too, with the GitHub account: ticked by itself when both profiles use the same GitHub account. One backup undoes all of it.

### Fixed
- Projects → Manage: the **Choose** buttons had the same colour as their rows in the dark theme, so they barely showed. They now take the card's colour, a shade apart, in both themes.
- MCP → claude.ai connectors: a blocked connector the account no longer has (removed on claude.ai, or come with a copied `settings.json`) stayed listed, and taking it off needed two steps (turn it on, then Forget). **Forget** now does it in one, deny rule included, once Check now has confirmed it is gone from the account.

## [0.8.0] - 2026-11-17

### Added
- Commands → **Built into Claude Code**: Claude Code's own slash commands (`/compact`, `/model`, `/rewind`, `/usage`…), read-only, in groups, with what each does and its other names. Above them, **Skills** lists every skill you can type as a command: the profile's, the plugins' (`/plugin:skill`) and the ones that come with Claude Code (`/simplify`, `/code-review`, `/loop`…). Both are read from the Claude Code you have installed, so they follow its updates: what a new version adds appears under **New in your version** (with the list cc-profiles comes with as a fallback). The filter at the top applies to all of them, and the weekly schema check reports the commands a new Claude Code version adds or removes.

### Fixed
- Going from MCP to Commands, Skills or Agents left the page stuck: the new tab was drawn with MCP's data before its own arrived, and stopped on the error.
- Settings → Hooks: the hooks of plugins are in the same table as the others, under a **From plugins** row, with their columns lined up, instead of in a second table under an all-caps heading.

## [0.7.9] - 2026-11-16

### Added
- **Commands**, a new tab next to Agents: the custom slash commands of each profile (`commands/review.md` is `/review`, `commands/git/commit.md` is `/git:commit`). Create one, edit its file, copy it to another profile or to all, delete it; `/cc-profiles` and the commands of plugins are shown read-only.
- **Hooks** in Settings: the commands Claude Code runs on its own events, a row each, from `settings.json` and `settings.local.json`. Add one with the event, the matcher, the command, a timeout and a status message, edit it (keys the form does not show are kept), copy it to another profile or to all, delete it. Plugin hooks are listed read-only, and **Turn off all hooks** (`disableAllHooks`) is a switch in General.
- **Keyboard shortcuts** in Settings: the shortcuts of `keybindings.json`, the file `/keybindings` opens, listed and edited as JSON, checked as Claude Code checks it, and copied to another profile or to all.
- **Disk space** in Health: what fills a profile's folder (conversations, file snapshots, task lists, shell snapshots, debug logs, pasted text and images), and what has been untouched for a number of days, moved into a backup with one button. **Keep conversations for (days)** (`cleanupPeriodDays`) is in Settings → General.

### Changed
- The settings options were checked against Claude Code 2.1.325.
- The tabs sit a little closer together, so all fourteen fit in one row on a wide window.

## [0.7.8] - 2026-11-16

### Added
- **Artifacts** in Settings → Replies: turn off the pages Claude Code publishes to claude.ai, in one profile or, with **Apply to all**, in every one (`"enableArtifact": false` in `settings.json`, the switch of Claude Code's `/config`).

### Changed
- Messages at the bottom right are easier to see: one width for all, a panel lifted off the page, with an icon, a solid **Undo** button and a close button (×) on one line. The backup's path moved to the message's tooltip, and Undo's tooltip names the operation it undoes.
- A click elsewhere in the page no longer hides the message with Undo: it goes away by itself, with its close button, or at the next change.

## [0.7.7] - 2026-11-11

### Fixed
- **Undo could undo the wrong operation.** A message with Undo stays on screen while the pointer is on it, so after two changes in a row two of them could be stacked, and Undo on the older one put back the files of an operation that was no longer the last. Now only the last operation has Undo, and only until you move on: a click anywhere else in the page, or the next change, takes the message with Undo away. The button names what it undoes (**Undo: GitHub settings of Work**), and if something else was done in the meantime, in another tab or by cc-profiles itself, it asks first, with the same warning as Backups → **Restore**.

### Added
- Profiles → GitHub shows, under each profile's fields, who its commits go out as now, with a ✓ when the email is the account's address, and a warning with **Use &lt;account&gt;'s** when it is not: an identity changed by mistake shows up there instead of in the history of your projects.

## [0.7.6] - 2026-11-11

### Fixed
- `install.sh` stopped on a new Mac, with "pipx, uv or Homebrew is required". With none of them it now installs uv first, with uv's official installer, in `~/.local/bin` (no `sudo`), and installs cc-profiles with it, on uv's own Python: neither Python nor Apple's developer tools are needed.
- `install.sh` with uv installs cc-profiles on uv's own Python, which Homebrew updates cannot remove (`UV_PYTHON` still chooses another).
- `install.sh` said which version it installed or updated from by asking the first `cc-profiles` in the `PATH`, which could be another, older copy: it now asks the copy it installed, and warns when your terminal would run another one first.

### Changed
- `install.sh` refuses to run with `sudo` (on macOS it would fill your home folder with files owned by root), runs nothing if its download was cut short, says how to open the Mac app, and, when Claude Code is not installed, how to install it.

## [0.7.5] - 2026-11-11

### Fixed
- Opened from the Mac app, cc-profiles said "Claude Code is installed, but your terminal cannot find it" although the terminal found it: apps opened from the Finder or the Dock get a minimal `PATH` from macOS, without the lines of `~/.zshrc`, and cc-profiles looked there. It now asks your login shell for the `PATH` a new terminal gets. The same went for the note that `~/.local/bin` is not in your `PATH` after creating or importing a profile.

## [0.7.4] - 2026-11-10

### Added
- **Browser for Claude**, in Skills and MCP servers: add a **local browser** (Playwright's MCP server, `npx @playwright/mcp@latest --isolated`) to a profile or to all of them, a Chrome that Claude Code starts on this computer with a clean profile, so nothing goes through the claude.ai account; and turn off **Claude in Chrome at start** (Enabled by default in `/chrome`) in a profile or in all. Claude in Chrome reaches Claude Code through the account, so people sharing one can drive each other's browser; the section explains it, and warns when Chrome connects at start in profiles of more than one account, since the extension serves one at a time.

## [0.7.3] - 2026-11-08

### Changed
- The plugin's `/cc-profiles:open` has Claude run `cc-profiles open` with its Bash tool, which asks for permission the first time, instead of running it by itself: the Claude plugin directory accepts commands that run by themselves only from Verified organizations. `/cc-profiles`, added by the app, still opens it at once.

## [0.7.2] - 2026-11-08

### Added
- A **Privacy** page in the documentation: what cc-profiles reads, what it keeps on your computer, and the services it talks to. The plugin links it (`privacyPolicyUrl`).

### Fixed
- The README and the Health guide said cc-profiles reaches only PyPI and the Claude Code installer: they now also list Anthropic (the plan limits, with each profile's own sign-in) and GitHub's public API (commit identities).

## [0.7.1] - 2026-11-08

### Changed
- The plugin's listing shows its name as cc-profiles, in lowercase, with keywords to find it.

## [0.7.0] - 2026-11-08

### Changed
- The plugin's description says what cc-profiles does and that it needs the cc-profiles app, installed with pipx, uv or Homebrew: the plugin only opens it.

## [0.6.9] - 2026-11-08

### Changed
- `/cc-profiles` (and the plugin's `/cc-profiles:open`), when cc-profiles is not installed, suggests `pipx`, `uv` or Homebrew instead of a `curl … | sh` line. The plugin has an icon and a link to its repository, for the Claude plugin directory.

## [0.6.8] - 2026-11-02

### Added
- **Automatic export**, in the About panel: every profile exported every day or every week, conversations included and never the login, into `iCloud Drive/cc-profiles exports` (or `~/.cc-profiles/exports`), keeping the last 3 of each. Off until you turn it on; **Export now** runs it at once, and the panel shows the last and next export.
- A profile whose folder is gone can be put back from its latest export: **Restore from export…** in the Profiles tab, with Undo. The Mac app sends a notification when a profile's folder disappears.

### Fixed
- **Import profile…** takes archives up to 2 GB: an export of a profile with its conversations easily passes the old 500 MB limit, which refused it.
- A GitHub account renamed after signing in: the GitHub CLI keeps the old name, which may now belong to someone else. cc-profiles asks `gh` whose account it really is, suggests the commit identity of that account (not of whoever has the old name now), and the GitHub table says **renamed** with the new name and **Sign in again…**.
- A new profile made from a base commits as its own GitHub account: the commit identity copied from a base signed in to another account is replaced by the new account's, and the message says so. A profile without an identity gets its account's right away, instead of at the next start.
- A profile whose folder was removed outside cc-profiles: the Profiles tab marks it **folder missing** and says to put the folder back or delete the profile, which still works. Every change that involves it is refused with that message, before anything is written: it no longer fails halfway with a `FileNotFoundError`, leaves an incomplete backup or creates loose folders where the profile was, and the checks at start no longer leave a failed backup each time.

### Changed
- Messages in the bottom right corner close sooner: after 3.5 seconds, 7 with **Undo**, 6 for errors (they were 6, 12 and 9). They still stay while the pointer or the focus is on them.

## [0.6.7] - 2026-11-01

### Added
- **Undo** in the message after every change: it restores that change's backup, as Backups → Restore does, and shows the tab again with the files as they are. The message stays 12 seconds, longer while the pointer or the focus is on it.
- Plan limits: while the page is open, cc-profiles checks them every 15 minutes, and says once when a limit reaches 90 %. The Mac app sends a notification instead, also with its window closed, and shows the 5-hour window's use next to its menu bar icon, with every account's limits in its menu.
- Usage tab: **Plan limits**, a chart per claude.ai account of the highest share of the weekly limit used each day, recorded whenever cc-profiles checks the limits (kept 90 days in `~/.cc-profiles/quota-history.json`).
- Projects → **Assign…** lists the projects the rule takes while you type, warns when it would move one that already has a profile, and can make a rule for **only this folder**.
- Skills, Agents and Memories editors: **Cancel** puts back what was last saved. It is enabled once something changes.

### Changed
- The page is dark by default, as is the Mac app's window until the page loads. The theme picker in the About panel (ⓘ) offers **Dark** and **Light**: the System option is gone, and a page that followed the system is now dark.
- About panel: when a new cc-profiles is out, its version number is written in orange.
- Buttons other than the orange ones stand out from the cards: a shade darker in the light theme, lighter in the dark one; text fields and dropdowns have a background of their own too.
- Profiles tab: on each Claude account card, the email, organization and role sit next to the name and plan, and the profiles using it, the account facts and when its limits were checked, with Refresh, share one line under the limits.
- Projects: a project only waiting for a profile is a grey note, listed after the ones to fix, and the number on the tab counts only those to fix.
- Delete a profile: when it has conversations or memories, moving them to another profile is the option already chosen.
- Backups: **Restore** is an ordinary button (Show changes comes first), and its confirmation lists the steps it undoes.
- Memories: the selected memory card has a dark outline instead of an orange one, which looked like the keyboard focus.
- Projects: **Merge into…** explains itself when you point at it.
- Memories: the selected project in the list has the same colors as the selected profile above it.
- Compare: **Settings** lists only the settings that differ, with how many of all; **Show all** brings back the ones that are the same.
- Compare: rows that differ have a hint of amber instead of a solid background (the **differs** and **only in** badges mark them), and the Plugins table has no empty header.

### Fixed
- At phone width, Projects and Backups show each row as a card, with the path or title on top and its buttons underneath, and the profile cards go two by two with short labels.
- Dialogs and side panels keep the keyboard focus inside them, and give it back to the button that opened them when they close.
- Placeholders in text fields are readable (WCAG AA contrast) in both themes.
- Settings no longer scrolls sideways at phone width.
- Memories: **also show projects without memories** has a larger checkbox, and its whole label can be clicked.

## [0.6.6] - 2026-11-01

### Added
- Settings: a **Voice** group for Claude Code's voice mode (`voice` in `settings.json`, the same as `/voice`): **Voice mode** on or off, **How to talk** (hold to talk, or tap to start and stop) and **Send on release**. It works with the claude.ai sign-in only. Settings checked against Claude Code 2.1.316.
- Profiles tab: **Claude accounts**, above the profiles, with a card for each claude.ai account they are signed in to: name, email, organization and role, plan (such as Max 5× or Team), member and subscribed since, extra usage, the plan's usage limits (moved here from the profile rows), and the profiles using it, with those whose sign-in is gone and need `/login` again. Profiles signed in to no account are listed below.
- Each account card shows when its limits were checked, with **Refresh** to ask claude.ai again; the bars take the card's whole width.
- About panel: **cc-profiles settings**, under the cc-profiles card and apart from Claude Code's settings, gathers the app's own choices: the theme, **Plan limits** (the plan's usage limits as what is used or what is left), the terminal for Open in Terminal and the daily update check.

### Changed
- Profiles → **GitHub**: every profile now has a commit identity. Left empty, **Commits by** is filled in from the profile's GitHub account: the name of its GitHub profile and its `…@users.noreply.github.com` address, which GitHub links to the account (your git config when there is no account). Profiles without one get it when cc-profiles starts, and an identity taken from the account follows it when you pick another account. Every change goes to the backup.

## [0.6.5] - 2026-11-01

### Added
- **Plan usage limits** in the Profiles tab: under the account of each profile signed in to claude.ai, how much of the 5-hour window and of the week is used (and of a single model's weekly limit, when the plan has one), with the time each resets; orange from 75 %, red from 90 %. cc-profiles asks claude.ai the way Claude Code's `/usage` does, with the profile's own sign-in, which it only reads: the token is never stored, shown or refreshed.

### Fixed
- Profiles tab at phone width: the buttons go under the profile instead of squeezing its text into a narrow column.

## [0.6.4] - 2026-10-31

### Changed
- The dialog to delete a profile is clearer: a red **Delete profile** button, one choice between deleting everything and moving its conversations, memories and history to a profile picked from a list, and **Delete it anyway** when a session is still open in it.

### Fixed
- **Check for updates** could keep saying there was no new version for a few minutes after a release, because PyPI's cache answered the previous one: the check now asks PyPI past its cache.
- Memories: closing **Move memory…** right after picking another profile no longer causes a page error.

## [0.6.3] - 2026-10-31

### Added
- **Shared memory**: a project's memory can be shared between profiles from the Memories tab (**Share with…**), so what Claude learns about the project with one account the other knows too. The other profile's own memories of it join the shared ones, after a preview; **Separate** gives it its own copy again. Conversations, history and settings stay per profile.

### Changed
- The theme (System, Light, Dark) is picked in the About panel (ⓘ), with the other cc-profiles settings, instead of a button in the header.

### Fixed
- Mac app: the About panel and the dialogs dim the whole window and reach its top edge, instead of leaving the title bar as a band in the page's color above them. The page now runs under the title bar and leaves room for the window's buttons.

## [0.6.2] - 2026-10-30

### Fixed
- After Homebrew updated Python under a running cc-profiles, buttons such as **Check for updates** failed with errors like `LookupError: unknown encoding: idna`, because the old Python's files were gone. The server now notices, starts again with the new Python, and the page reloads by itself.

## [0.6.1] - 2026-10-30

### Added
- **Open in Terminal** on Linux, in a graphical session: GNOME Terminal, Konsole, Xfce Terminal, kitty, Alacritty, WezTerm, Ghostty or the system's default terminal, picked in the About panel when more than one is installed.
- Settings: **Idle compaction** (`idleCompaction`), new in Claude Code's /config: compact a long conversation while the session is idle. Settings checked against Claude Code 2.1.314.

### Changed
- The page runs only its own scripts: the Content-Security-Policy no longer allows inline scripts except two with a nonce that changes at every load, so text slipping through unescaped could not run as code. The UI is now `index.html`, `app.css` and a script file per area, still with no build step.

### Fixed
- On a busy Mac some of the page's requests could fail with a reset connection: the server now queues up to 64 connections instead of 5.
- The weekly settings schema check reported Theme and four other /config items as gone after Claude Code 2.1.310, which builds them just before the panel's list: it now looks there too.

## [0.6.0] - 2026-10-28

### Added
- `/cc-profiles` and `cc-profiles open` show cc-profiles in the Mac app when it is installed, instead of a browser tab.
- Open in Terminal: a button on every project opens its folder in a new terminal window with Claude Code running in the profile you pick. Terminal, iTerm or Ghostty, chosen in the About panel. On macOS, in the app and in the browser.
- Mac app: zoom with ⌘+, ⌘− and ⌘0, remembered between launches; ⌘, for Settings, ⌘F to search, ⌘1 to ⌘9 for the tabs.
- Mac app: a badge on the Dock icon when a new version is out, and one notification per version.
- Drop a profile's `.zip` on the page to import it. In the Mac app, drop a folder to relink a project to it; both also work on the app's Dock icon.
- Mac app: an optional menu bar icon with the server's status and your recent projects, each opening in a terminal with Claude Code; Open at Login.
- Mac app: if the server stops while the app is open, the app starts it again.
- Mac app: Open in Claude Code in the Finder (right click on a folder → Quick Actions), in the profile the rules give the folder, or one you pick.
- Mac app: right-click the Dock icon for your recent projects, each opening in a terminal with Claude Code.
- Mac app: the window opens where it was, at its size, on the tab it was on.

- The Mac app is added by itself on macOS: by `install.sh`, or the first time cc-profiles starts, however it was installed or updated (pipx, uv, Homebrew). An app you delete stays deleted. `install.sh --no-app`, or `cc-profiles install-app --off`, keeps it from being added.
- `install.sh` installs with Homebrew when there is neither pipx nor uv.

### Changed
- `install.sh` updates cc-profiles with the tool that installed it (pipx, uv or Homebrew) instead of adding a second copy with another; with uv it now really updates, and rebuilds an environment broken by a Python update. It restarts cc-profiles if it was running an older version, and says which version it installed or updated from.
- A new icon for the Mac app: the two mascots on a warm dark square lit from above, with a soft light behind them and a shadow under each, easier to spot in the Dock.
- The Mac app's title bar takes the page's background, light or dark, and follows the theme you pick, instead of a grey bar above the page. An app added with 0.5.9 gets both at the next start of cc-profiles.

## [0.5.9] - 2026-10-28

### Added
- **Mac app**: `cc-profiles install-app` adds `~/Applications/cc-profiles.app`, cc-profiles in a window of its own with its icon in the Dock, found in Spotlight and Launchpad. It starts the server when it opens and stops it when it quits, if it started it; links to other sites open in your browser and exports go to Downloads. The app is put together on your Mac from a small Swift program shipped with cc-profiles, so macOS opens it without asking for an Apple signature. The About panel (ⓘ) says whether the app is installed and adds or updates it with **Add Mac app**. cc-profiles keeps it up to date after an update, and `cc-profiles uninstall` removes it.

## [0.5.8] - 2026-10-26

### Added
- **Mods** in the Plugins tab: plugins of function hooks, which change Claude Code itself, are marked **mod**, with what they add (pane, band above the prompt, status line, slash commands…), the events they hook, and in orange what they can reach (network, programs, files, model calls), read from their source without running it.
- **Copy to…** in the Plugins tab copies a plugin installed for every project to another profile as `/plugin` would install it there (files, `installed_plugins.json` entry, marketplace), and enables it, with a backup.
- **Mods** in Compare: the mods only one profile has, with **Copy to …**, and those turned on in one profile only.

## [0.5.7] - 2026-10-13

### Changed
- **A profile's GitHub CLI folder lists only the account it uses**, so a Claude Code session of that profile sees no other account to switch to. When cc-profiles starts, and when you pick another account for a profile, the other accounts leave that profile's folder (with a backup); they stay listed in Default's folder or in `~/.config/gh-accounts`, so you can still pick them. Default's folder (your terminal's) and a folder with a token written in `hosts.yml` are left as they are.

### Fixed
- A `config.json` that could not be read for a moment (an editor half way through saving it) or that was not valid JSON was replaced with the defaults, losing the rules and the profile list. cc-profiles now reads it again for half a second, and if it stays broken keeps it as `config.broken-<date>-<time>.json` before starting from the defaults.
- `scripts/release.py` no longer stops at the merge when GitHub cancels a check it left in the queue: it starts the cancelled checks again, twice at most, and stops with their names if one fails. `release.py resume` finishes a release that stopped half way, skipping the steps already done.

## [0.5.6] - 2026-10-13

### Fixed
- A folder renamed, moved or deleted while the page was open showed only after a reload. The page now reads the profiles and projects again when you come back to its tab or window, and redraws the Projects and Health tabs if something changed.
- **Relink…** and **Run the checks again** search the folders afresh, so a folder moved in the last minute is suggested right away.

## [0.5.5] - 2026-10-11

### Added
- **Choose…** next to the folder fields of **Relink…** and **Try a folder**: it opens your system's folder dialog (Finder's on macOS, `zenity` or `kdialog` on Linux) and fills in the full path, which a browser never gives a web page. Where there is no dialog, such as WSL, a folder browser opens under the field, from `~` down, with hidden folders on request.
- **Merge into…** next to **Relink…** (Projects and Health): merges a project whose folder is gone into another project of the same profile, picked from a list (same folder name first, with a filter). A preview says how many conversations, memories and prompts go in and which files the target already has; the target keeps its own, the originals go to the backup.

## [0.5.4] - 2026-10-09

### Added
- **Agents** tab: the subagents of each profile (`agents/<name>.md`) as cards, with their model, tools and color. **New agent…** and a click on a card open a form for the fields Claude Code reads (name, description, model, effort, permission mode, max turns, color, allowed and disallowed tools) and the instructions; other keys of the file are kept, and **Edit file…** edits it whole. **Copy to…**, **Copy to all…** and **Delete**, each with a backup; agents from plugins are listed read-only, and Compare shows the agents only one profile has. Shortcut `g a`. The new Agents guide also explains how to use an agent in Claude Code: by itself from its description, by name, with `@`, or as a whole session with `claude --agent`.

### Fixed
- The **More** menu of the tab bar no longer stays once it has appeared: the tabs are measured without it, so they return to the row as soon as they fit again.

## [0.5.3] - 2026-10-08

### Added
- `cc-profiles uninstall` removes cc-profiles in one go: it stops the server, removes the `/cc-profiles` copies it wrote and the profile by folder line (with a backup), then uninstalls the app with the tool it was installed with (pipx, uv, Homebrew or pip). `--purge` also deletes `~/.cc-profiles`. `cc-profiles reinstall` installs it again from scratch when something is broken, keeping settings, templates and backups, and restarts the server if it was running. Both say what they will do and ask first (`--yes` skips the question); neither touches your profiles.
- Every profile has its own GitHub account: a GitHub CLI folder named after it (`~/.config/gh-<id>`; Default keeps `~/.config/gh`), created when cc-profiles starts and for every new profile, with `GH_CONFIG_DIR` in the profile's `env`. In Profiles → **GitHub** each profile picks any account signed in on the computer, without signing in again (tokens stay in the keychain and are never read or copied); **Another account…** gives the sign-in command for that profile's folder, ready to copy; its commit name and email are written in the same row; as in Settings, the changes are marked and saved together with **Save changes**, in one backup. Under it, **Accounts** lists every GitHub account signed in on the computer with the profiles using it: **Add account…** signs in a new one in `~/.config/gh-accounts` without changing any profile, **Remove…** takes one no profile uses off every folder (its token stays in the keychain; the command to delete it is given). The profile cards and the About panel show the GitHub account. A warning, with the command to copy, says when git does not ask `gh` for passwords (`gh auth setup-git`). Every change goes to the backup.
- MCP tab: a **claude.ai connectors** section. Connectors come with the claude.ai account, so every profile signed in with it has the same ones; now each profile can keep some out. A switch per connector adds a deny rule for the whole connector (`mcp__claude_ai_Gmail`) to the profile's `settings.json`, and **All connectors** sets `disableClaudeAiConnectors`, so Claude Code does not connect any of them in that profile. The list follows the account by itself: opening the tab runs `claude mcp list` in the profile (at most once an hour, or with **Check now**), so connectors removed or renamed on claude.ai leave the list and new ones appear, without cc-profiles ever reading the token. **Forget** removes one by hand when the check cannot run. Every change goes to the backup.

### Changed
- Switches that are on take the logo's orange (`#d97757`), like the mascot and the primary buttons, in both themes.
- The profile switches (Skills, MCP, Memories, Settings…), the status line and theme pickers have room inside: the options sit in rounded pills inset from the border, with more space around each name.
- The Profiles tab stays where you are after a change (sharing, profile by folder, GitHub) instead of jumping back to the top.

## [0.5.2] - 2026-10-08

### Added
- cc-profiles checks for updates by itself, at most once a day: a few seconds after it starts and every day while it runs. A new version shows an orange dot on the ⓘ button, a notice once per version, and the **Update** button at the top of the About panel, next to Refresh, lights up in the logo's orange (grey and not clickable while there is nothing new), with the new version written at the bottom of the panel; nothing is installed until you click. PyPI sees your IP address: untick **Check for updates automatically** in the About panel (`"update_check": false`) to check only when you click.

### Changed
- `/cc-profiles` is added to Claude Code by the app itself: the first time cc-profiles starts, however you installed it (pipx, uv, Homebrew), it writes the command in every profile, and after an update it rewrites the copies it wrote, so `restart` and `stop` always work. A copy you delete stays deleted. The command now calls cc-profiles by its full path (`~/.local/bin/cc-profiles`, `/opt/homebrew/bin/cc-profiles`, or Python with `-m cc_profiles` for pip), so it works even when Claude Code's `PATH` does not have cc-profiles, as often happens with `pip install --user`; if you reinstall cc-profiles another way, its next start points the command to the new place. `cc-profiles install-command` is no longer part of the install instructions; `cc-profiles install-command --off` (run by `install.sh --no-command`) tells cc-profiles never to add it. If you installed with `--no-command` before this version, the first start adds the command once: remove it as the Uninstall page shows, after `install-command --off`.
- `cc-profiles` in a terminal, while cc-profiles is already running (started by `/cc-profiles` or in another terminal), opens your browser on it instead of saying the port is busy. The port message is now only for another program on the port.
- The logo moves: its two mascots hop and blink once when the app opens; each time the pointer reaches the title they make another gesture, in turn (blink, look at each other, wiggle the antennas, peek, jump together); and while a panel loads they hop in turn instead of the round spinner. The logo of the documentation site makes the same moves. The mascot behind is now drawn whole, and the one in front has a border as wide as the gap between them: at rest the logo looks as before, and when they move the one behind is never cut. With reduced motion turned on in the system, the logo stays still and the loading mascots only fade in and out.
- Filter chips (Needs attention, All, a profile…) and the status line presets have the same rounded corners as the buttons, and color on hover like them; so do the profile switches above Skills, MCP, Memories and the other tabs. Dropdowns have even room inside and their own arrow in the theme's colors (the browser's arrow sat on the border). The **New profile** button of the Profiles tab no longer starts with a +. Primary buttons (Assign…, Relink…, Move to …, the confirmations) take the logo's orange, with dark text, and turn a lighter orange on hover.
- Notices at the bottom right follow the theme: light in light mode, dark in dark mode (they were always inverted); errors have a red border.
- Documentation site: links, the current page in the sidebar and On this page, and the Install button take the logo's orange (`#d97757`), like the app's buttons; Install has dark text and turns a lighter orange on hover. The page text starts closer to the sidebar: the sidebar is as wide as its longest label.

### Fixed
- Tests never write into the real home: a test started the server in its own process, which with the automatic `/cc-profiles` command wrote into the real profiles; a check now fails the run if the real `~/.cc-profiles/config.json` or a profile's command changes. The usage CSV test also passes right after midnight.

## [0.5.1] - 2026-10-07

### Added
- **What's new** after an update: the next time you open cc-profiles, a window shows what changed since the version you used before (once; nothing is fetched from the internet, the notes come with the app). Open it any time from the About panel.
- **Report a problem…** in the About panel opens a GitHub bug report with the versions of cc-profiles, Claude Code, Python and your system filled in. The About panel also shows the system.
- **Homebrew**: `brew install andreaiannarone/cc-profiles/cc-profiles`, and **Update to …** in the app runs `brew upgrade cc-profiles` for a Homebrew install. The release script updates the tap at every release.
- **Windows through WSL 2**: under WSL the app opens in the Windows browser (`wslview`, or Windows' `start`), and the About panel and bug reports say WSL. The documentation explains how to install it there.
- Documentation: new pages Why cc-profiles, Uninstall, Glossary and What's new (the changelog, rebuilt by the release script). Search finds sections, not only pages, and opens the page at that section. Screenshots open full size on click, are cropped to the content, and the How-to guides show the dialogs they talk about (move, relink, new profile, copy to all). The page-not-found page suggests the pages closest to the address you typed. Each page ends with a link to open an issue about it.
- Documentation: four How-to guides (separate work and personal, move a project, relink a moved folder, share skills between profiles), worked examples in Memories, Conversations and Plugins, and a screenshot of the tab in each guide, in light or dark like the site. Each page ends with links to the previous and next page and shows the date it was last updated; section titles have a # link to share them.
- A test checks the images and HTML links of the documentation, and anchors with an underscore (`#search_roots`) are now checked like the site builds them.

### Changed
- Screenshots and demo GIFs regenerated: the light ones showed a "Claude Code is not installed" notice that came from the screenshot sandbox. `make_screenshots.py` also captures Projects, Profiles, Backups and Health.
- Documentation site: the sidebar looks like On this page (a thin line on the left, the current page in orange with its bar). Each sidebar group has an icon, like On this page. Each page shows its group above the title. On tablets and phones, a bar under the header shows where you are (Guides › Settings) and opens the menu as a drawer from the left (closes with Esc, a tap outside or a link). Responsive: from 561 to 860 px wide the page now switches to one column with the Menu (the sidebar was hidden there); on phones, tables are more compact and show a shadow where they continue sideways. Less empty space at the bottom of the page. The sidebar and On this page show their scrollbar only while the pointer is over them, fading in and out.
- Documentation site: the page uses the full width of the window, aligned with the header; long commands no longer slide under the copy icon; thinner scrollbars. README images regenerated.

## [0.5.0] - 2026-10-06

### Changed
- README: the status line editor has its own line in Key Features.

## [0.4.9] - 2026-10-06

### Added
- Documentation site, search engines and AI assistants: a meta description per page, canonical URLs, link previews (Open Graph, Twitter), structured data (the app, each page, breadcrumbs, the FAQ), `sitemap.xml`, `robots.txt` that welcomes AI crawlers, `llms.txt` and `llms-full.txt`, a 404 page, and a new **FAQ** page.
- Documentation site: a copy icon on every code block copies the command with one click (a check mark confirms it); an **On this page** column on the right lists the page's sections and highlights the one you are reading, and scrolls smoothly to the one you click (unless the system asks for reduced motion); an **Install** button in the header opens the install instructions.

## [0.4.8] - 2026-10-06

### Added
- Backups: **Keep** marks a backup that no cleanup deletes, automatic or by hand; it cannot be deleted until Keep is turned off.

### Changed
- Backups: the automatic cleanup is always on, 90 days by default (or 15, 30, 60); *never* is gone. On the first start after updating, backups older than 90 days are deleted unless you keep them.

## [0.4.7] - 2026-10-06

### Changed
- Usage: the periods are 7, 14, 30 and 90 days (365 is gone).

## [0.4.6] - 2026-10-06

### Added
- Settings → Status line: **Presets** fill the editor in one click (pieces, order, brackets, separator, colors and rate limits): *Essential*, *Developer*, *Usage* and *Like a hand-made one*. Nothing is saved until **Save status line**; the preset that matches the editor is shown as selected.
- Search in the documentation site: a box in the header (`/` focuses it, arrow keys and Enter pick a result, Esc closes) over `search.json`, built by GitHub Pages from the sidebar's pages. Every word must match; titles rank first; up to 8 results with the words highlighted.
- © 2026 Andrea Iannarone, linking https://andreaiannarone.com, in the README footer, the documentation site's footer and the About panel.
- Backups: **Show changes** lists what an operation did in plain words (files copied before a change, files that did not exist, moves from → to, folders and links created, items kept instead of deleted) and, for each copied text file, a diff between the copy in the backup and the file as it is now. JSON is compared with sorted keys; login credentials, MCP environment variables and headers and token-like values are never shown. Diffs stop at 2,000 lines, and files over 512 KB or binary are only named. `GET /api/backups/changes`, read-only.
- Usage: **Export CSV** downloads the current profile and period, one row per day and model with tokens by kind, replies and estimated cost (`GET /api/usage.csv`).
- Usage: **Most expensive sessions**, the 10 conversations with the highest estimated cost in the period, with their first prompt, project, profile, date, replies and tokens; a click opens the conversation in the Conversations tab.
- **Profile by folder**: `claude` can start in the profile of the folder you are in. `cc-profiles which [PATH]` prints the profile the rules give a folder (`--dir` prints its config folder), with the same matching as the Projects tab, and runs in about 50 ms without loading the server. `cc-profiles shell-init zsh|bash` prints a `claude` shell function that sets `CLAUDE_CONFIG_DIR` from it, leaves it unset for the default profile and for folders without a rule, never overrides a value you set, and falls back to plain `claude` when cc-profiles is missing. The Profiles tab has a **Profile by folder** section: the rules as folder → profile, a switch that adds or removes one marked line in `~/.zshrc` (or the bash files, for bash users) with a backup, and a field to try a folder. New endpoints `GET /api/shell`, `GET /api/shell/which` and `POST /api/shell`.

### Changed
- Tests: coverage of the servers the tests start is measured again (their SIGTERM handler skipped saving it), new tests bring it from 90% to 94%, and CI fails when the total drops below 92%.
- New profile from a template: the same "Share with Default" choices as the other bases. A shared item is linked to the source profile instead of being filled from the template, and the dialog and the confirmation say what that skips (*skills: shared with Default, the template's 3 skills are not copied*). Templates never hold plugins: sharing `plugins` is how such a profile gets the source's plugins. With a template only `plugins` is ticked by default.
- `/api/templates` lists what each shareable item of a template holds (`counts`), and `/api/templates/create` takes `share` like `/api/profiles/create`.

### Fixed
- Status line: with the rate limits shown as left, a reset less than a minute away reads `<1m` instead of `0m`.
- Accessibility: section titles in the tabs are `h2` (and their groups `h3`) under the page's `h1`, instead of skipping a level; they look the same. The browser test now also fails on axe's `heading-order` rule.
- `scripts/release.py`: the last step deletes the release branch on origin only if `git ls-remote` still lists it, and otherwise says GitHub already deleted it, instead of printing a failed push.
- The Conversations tab no longer fails on a conversation with a malformed line (a `message` that is not an object).

## [0.4.5] - 2026-10-06

### Added
- The documentation has its own site, https://cc-profiles.andreaia.com, with the app's logo, colors and theme switch; PyPI links to it.

### Changed
- README: links and images are absolute, so the PyPI page shows the screenshots and opens the guides; the documentation list has every guide, and the status line page is described as the Settings editor it now is.
- Documentation brought up to date with the code: the architecture (a package, not one file), what is read from conversations, the Save changes bar and status line editor in DESIGN.md, the test-only environment variables, and `cc-profiles restart` wherever a restart is needed.

## [0.4.4] - 2026-10-06

### Added
- **Usage** tab (`g u`): tokens and an estimated cost for all profiles or one, over the last 7, 30, 90 or 365 days: totals, cache read share, a bar chart per day, the top projects, every model and, for all profiles, each profile. It reads the usage Claude Code records on every reply, counting each reply once even when it is split over several lines, copied into a resumed conversation or present in two profiles, and includes subagent conversations. The cost uses Anthropic's list prices per model family and says so: subscription plans are not billed per token. Read-only, and each conversation file is parsed once until it changes.
- Settings → Status line: a **Tokens** piece shows `question:12k session:1.2M`, the tokens since your last prompt and in the whole session, read from the conversation file at each refresh. **Rate limits: Used / Left** shows the 5-hour and weekly limits as the share left, with the time until the reset once half or less is left (`5h:22%→1h20m 7d:59%`). Status lines saved before keep showing the share used.
- `/cc-profiles restart` and `/cc-profiles stop` inside Claude Code restart or stop the app, like `cc-profiles restart` and `cc-profiles stop` in a terminal. They run `cc-profiles open restart` and `cc-profiles open stop`. A command added by an older version gets them when you run `cc-profiles install-command` (or the install script) again.
- `scripts/release.py next` (or `<version>`) makes a release from start to finish: checks, version bump, dated CHANGELOG section, pull request, merge, tag, then waits for the wheel on PyPI. `--dry-run` prints every step.
- A weekly workflow installs the latest Claude Code, checks the Settings tab's options against its settings schema and `/config` panel with `scripts/check_settings_schema.py`, and opens an issue when they differ. The `/check-settings-schema` skill runs the same script first.
- `scripts/check_js.py` type-checks the UI's JavaScript with TypeScript (`--checkJs`, no build step), in CI too.

### Changed
- Updating from the About panel right after a release: when PyPI's download index does not have the new version yet (pip's *No matching distribution found*, pipx's *already at latest version*, or an update that changed nothing), the app says the version was just published and to try again in a few minutes, with a **Try again** button. pip's output is under *Details*.

### Fixed
- The status line preview runs in a sample project (`~/code/api`, branch `main`) instead of the app's own folder, and the profile's name is found even when the home folder is reached through a symlink.
- The README shows the Usage tab and the status line editor.
- Confirmations opened from the About panel (such as **Update to …**) now show above it: on windows narrower than about 1600px, their buttons were hidden under the panel.

## [0.4.3] - 2026-10-06

### Changed
- Settings → General no longer lists Model: pick it with `/model` in Claude Code, or edit `model` in the advanced editor. The first group is now called Replies.
- Settings → General: changes wait for **Save changes** (or **Cancel**) in a bar at the bottom, which counts them and marks the changed rows, and are saved together in one backup. The page no longer jumps to the top after a save, in General, CLAUDE.md, permissions and the advanced editor.

## [0.4.2] - 2026-10-06

### Added
- Settings → **Status line**: build one from 17 pieces (path or folder, git branch with `*` for uncommitted changes, profile, account email, model, effort, output style, pull request, context used, session cost, lines changed, session time, 5-hour and weekly limits, terminal, time), in the order you drag them into, each with its own brackets (none, `( )`, `[ ]`, `{ }`, `⟨ ⟩`), with a separator and colors of your choice and a live preview in color; or set your own command. Padding, refresh interval and the vim indicator too. The built-in one is a small `sh` + `jq` script in the profile folder, shown before you save, that names the right profile even through a shared `settings.json` and keeps working in a shell with a broken locale. **Apply to all…** puts it in every profile in one backup.

### Changed
- Automatic backup cleanup: pick 15, 30, 60 or 90 days. A 180 or 365 already set keeps working until you change it.
- Settings: the **General** section now has the same settings as Claude Code's `/config` panel, in groups (Model and replies, Interface, Editor and files, Notifications and updates, Commits and pull requests), plus the commit and pull request attribution as on/off switches. The keys `/config` keeps in `.claude.json` (Auto-compact, Verbose output, Diff tool, Editor mode and more) are written there, so Editor mode now goes where Claude Code reads it. Dropdowns name their default value. Effort level, Renderer, Days to keep conversations and Session link are no longer listed: they are not in `/config` (edit them in the advanced editor).

## [0.4.1] - 2026-10-05

### Added
- `cc-profiles restart` stops the server running in the background and starts it again, for example after an update; `cc-profiles stop` only stops it. A write in progress finishes first, and only cc-profiles is ever stopped: every response now carries the server's pid.

### Changed
- Settings: **Commit attribution**, **Pull request attribution** and **Session link in commits** edit Claude Code's `attribution` object, which replaces the deprecated `includeCoAuthoredBy`. An empty text is kept, since it means no attribution. *Co-authored-by in commits* now shows only while a profile still has it, without copy or apply-to-all, so it can be removed.
- The tabs are a single row again, under the profile cards, styled like GitHub's: an icon before each name, an orange underline on the active one. The sidebar and the group switcher of 0.4.0 are gone: on a narrow window the tabs that do not fit go into a **More** menu, and the active tab always stays in view.

### Fixed
- The favicon now shows in Safari, which ignores the inline SVG one: the server also sends it as PNG, `/favicon.ico` and `apple-touch-icon.png`, drawn from the same pixel mascot.
- The *cc-profiles* title no longer wraps at its hyphen on medium-width windows.

## [0.4.0] - 2026-10-05

### Added
- Keyboard shortcuts: `/` focuses the search, `g` then a letter opens a tab (`g p` Projects, `g h` Health…), `?` lists them all. A keyboard button in the header shows the same list.
- The browser smoke test runs axe-core on every tab, the shortcuts dialog, the About panel and phone width, in light and dark themes, and fails on serious or critical accessibility problems (`axe-playwright-python` in the `ui` extra).
- Previews for deleting a profile (what is merged where, the launcher or alias removed, the config entry, the folder that goes to the backup) and for sharing or separating an item (the own copy and the items only it has, the link, what is created in the source), shown in their confirmations. New read-only endpoints `GET /api/profiles/delete/preview` and `GET /api/sharing/preview`.
- Apply to all profiles: a setting's value (Settings, **Apply to all…**), a permission rule (**Add a rule to every profile…**), a skill and an MCP server (**Copy to all…**). Each is one operation with one backup covering every profile, and the confirmation lists the profiles changed and the ones skipped, with the reason.
- Automatic backup cleanup, off by default: in the Backups tab, delete backups older than 30, 90, 180 or 365 days when the app starts and once a day. It never deletes a backup from the last 24 hours, nor an incomplete one that has not been restored. Stored as `backup_keep_days` in `config.json`.
- Profile templates: save a profile's settings, `CLAUDE.md`, permissions, skills, agents, commands, output styles and MCP servers as `~/.cc-profiles/templates/<name>.zip` (never conversations, memories or credentials) and pick *From template: …* in New profile. **Templates…** in the Profiles tab lists, saves and deletes them.
- Test coverage, servers started by the tests included, measured in CI and shown in the run summary (see CONTRIBUTING).
- `tests/bench_home.py` times every tab on a large generated home.
- `scripts/make_screenshots.py` regenerates the README screenshots (now six: Conversations and Compare added), the demo GIF and the social preview from the real app on the sandbox home.
- A test that starts a real process named `claude` and checks that its profile is reported as in use.

### Changed
- The eleven tabs are grouped: Content, Extensions, Profiles and System. From 1100px they form a sidebar; on narrower windows a group switcher shows one group's tabs at a time, with a red dot on a group that needs attention.
- Better contrast: the amber of "session open" and warnings is darker in the light theme, and the *default* badge in Settings is outlined instead of faded (both were under 4.5:1).
- Much faster on large homes. On a test home with 2,000 projects and 20,000 conversations, Projects opens in 0.4–0.6 s instead of 25–26 s, Memories and Conversations in 0.3 s instead of 20–22 s, Health in 0.8–2.2 s instead of 31–37 s, and Search in 0.4–1.9 s instead of 16–23 s. Files that did not change since the last read are not read again: each cached result is checked against the file's modification time and size first. The app also reads the first tabs' data in the background when it starts.
- Health looks for moved project folders with a single walk of the search roots, instead of one walk per missing folder.

### Fixed
- A prompt-history line that is valid JSON but not an object (for example `3`) no longer breaks the project list. Health counts it as a broken line.

## [0.3.0] - 2026-10-05

### Added
- Conversations tab: read the conversations of each project (title, dates, prompt and reply counts, a read-only viewer), and move one to another profile with its file snapshots, or delete it.
- A browser smoke test (`tests/test_ui.py`, run in CI) opens every tab in Chromium and fails on JavaScript errors or Content-Security-Policy violations.
- Search everything: a field in the header searches projects, memories, skills, MCP servers and CLAUDE.md in every profile, with highlighted excerpts; clicking a result opens it.
- Compare tab: two profiles side by side (settings, permissions, skills, MCP servers, CLAUDE.md, plugins), with copies of what differs through the usual operations.
- Export a profile as a `.zip` (with or without conversations, never with login credentials) and import it on another computer, from the Profiles tab.
- Plugins tab: the plugins installed in each profile, their version, marketplace and scope, with a switch to enable or disable each one.

### Fixed
- Conversations are read whatever the spacing of their JSON lines.

### Changed
- An operation that fails halfway keeps its backup: the steps done so far are journaled, the backup is labelled "incomplete" and Restore undoes them.
- The page is served with a strict Content-Security-Policy and cannot be framed by other sites.
- CI and release workflows use the current GitHub Actions (checkout and setup-python v7, upload-artifact v7, download-artifact v8), off the deprecated Node 20.
- Dependabot opens one weekly pull request with GitHub Actions updates; CodeQL scans the Python server and the UI's JavaScript.
- Security issues are reported privately through GitHub's *Report a vulnerability* (see SECURITY.md).
- A social preview image for the repository (`docs/assets/social-preview.png`).

## [0.2.2] - 2026-10-05

### Added
- Check for updates in the (i) panel: asks PyPI for the latest version only when you click, and updates a pipx or uv install with one click, then restarts the app.

## [0.2.1] - 2026-10-05

### Added
- New profiles get the `/cc-profiles` command automatically.

### Fixed
- Creating an empty profile that shares `settings.json` failed with "File exists".
- Items chosen for sharing when creating a profile are created in the source profile if missing, instead of being silently left out.
- For contributors: the sandbox hook no longer reads the body of a here-document (a commit message, say) as commands.

### Changed
- cc-profiles is on PyPI: the install script and the docs install it from there (`pipx install cc-profiles`).

## [0.2.0] - 2026-10-05

### Added
- Documentation in `docs/`: getting started, concepts, a guide per tab, status line, configuration reference, troubleshooting, architecture, Claude Code's on-disk formats, HTTP API.
- Tests that check every relative link and anchor in the documentation.
- `cc-profiles open`: starts the server in the background if needed, opens the browser and returns.
- `cc-profiles install-command`: adds the `/cc-profiles` command to Claude Code in every profile, with a backup.
- `install.sh`: installs cc-profiles with pipx or uv and adds the `/cc-profiles` command.
- `.claude/` folder for contributors using Claude Code: permissions, a hook that blocks starting the app on the real home folder, and the `/sandbox` and `/check-settings-schema` skills.
- CI runs `install.sh` on Linux and macOS and lints it with shellcheck.
- Claude Code plugin marketplace in this repository, with the `/cc-profiles:open` command that runs `cc-profiles open`.
- Project logo, also next to the web UI's title, a one-mascot favicon, and technology badges in the README.
- Skills and MCP tabs: for each profile, browse, create, edit, copy and delete skills, and add, edit, copy and remove MCP servers (user or project scope). Values of environment variables and headers stay out of the list.
- Profile cards and the Profiles tab show the account each profile is signed in with.

- Theme button next to (i): System, Light or Dark, remembered per browser and applied before the page is drawn.

- Move preview: every file and folder a project move touches, before confirming.
- Delete old backups: every backup older than 7, 30, 90 or 365 days, in one go.

### Changed
- "Session open" also detects running `claude` processes and the profile they use, not only conversations written in the last 2 minutes. Moves warn when a session may write `.claude.json` back.
- Settings checked against Claude Code 2.1.289; custom themes (`custom:…`) are kept.
- License: GPL-3.0-or-later instead of MIT, from this release on. Version 0.1.0 stays available under MIT.
- Settings: output styles use Claude Code's own descriptions, shown under the menu, are grouped into built-in and custom, and the duplicate "Default" entry is gone.

## [0.1.0] - 2026-10-02

First public release.

### Added
- Projects tab: see where each project lives, move it between profiles, relink it after moving its folder, assign it with path rules.
- Memories tab: browse, edit, move and delete project memories, keeping `MEMORY.md` in sync.
- Profiles tab: create (empty or copied), rename, change the command, delete (optionally merging into another profile); share skills, plugins, agents, commands, `CLAUDE.md` and `settings.json` through symlinks.
- Settings tab: general settings with dropdowns checked against the Claude Code settings schema, `CLAUDE.md` editor, permissions, raw JSON editor, auto-updates.
- Backups tab: every operation is journaled and can be restored; restores can be undone too.
- Health tab: login, config validity, links, memory indexes, orphan projects with candidate folders.
- About panel: Claude Code version, account and plan per profile, installed content; installs Claude Code with the official installer if missing.
- `cc-profiles label` command for status lines.
- Launcher scripts in `~/.local/bin` for new profiles.
- End-to-end test suite on a fake home.

[Unreleased]: https://github.com/andreaiannarone/cc-profiles/compare/v0.9.7...HEAD
[0.9.7]: https://github.com/andreaiannarone/cc-profiles/compare/v0.9.6...v0.9.7
[0.9.6]: https://github.com/andreaiannarone/cc-profiles/compare/v0.9.5...v0.9.6
[0.9.5]: https://github.com/andreaiannarone/cc-profiles/compare/v0.9.4...v0.9.5
[0.9.4]: https://github.com/andreaiannarone/cc-profiles/compare/v0.9.3...v0.9.4
[0.9.3]: https://github.com/andreaiannarone/cc-profiles/compare/v0.9.2...v0.9.3
[0.9.2]: https://github.com/andreaiannarone/cc-profiles/compare/v0.9.1...v0.9.2
[0.9.1]: https://github.com/andreaiannarone/cc-profiles/compare/v0.9.0...v0.9.1
[0.9.0]: https://github.com/andreaiannarone/cc-profiles/compare/v0.8.9...v0.9.0
[0.8.9]: https://github.com/andreaiannarone/cc-profiles/compare/v0.8.8...v0.8.9
[0.8.8]: https://github.com/andreaiannarone/cc-profiles/compare/v0.8.7...v0.8.8
[0.8.7]: https://github.com/andreaiannarone/cc-profiles/compare/v0.8.6...v0.8.7
[0.8.6]: https://github.com/andreaiannarone/cc-profiles/compare/v0.8.5...v0.8.6
[0.8.5]: https://github.com/andreaiannarone/cc-profiles/compare/v0.8.4...v0.8.5
[0.8.4]: https://github.com/andreaiannarone/cc-profiles/compare/v0.8.3...v0.8.4
[0.8.3]: https://github.com/andreaiannarone/cc-profiles/compare/v0.8.2...v0.8.3
[0.8.2]: https://github.com/andreaiannarone/cc-profiles/compare/v0.8.1...v0.8.2
[0.8.1]: https://github.com/andreaiannarone/cc-profiles/compare/v0.8.0...v0.8.1
[0.8.0]: https://github.com/andreaiannarone/cc-profiles/compare/v0.7.9...v0.8.0
[0.7.9]: https://github.com/andreaiannarone/cc-profiles/compare/v0.7.8...v0.7.9
[0.7.8]: https://github.com/andreaiannarone/cc-profiles/compare/v0.7.7...v0.7.8
[0.7.7]: https://github.com/andreaiannarone/cc-profiles/compare/v0.7.6...v0.7.7
[0.7.6]: https://github.com/andreaiannarone/cc-profiles/compare/v0.7.5...v0.7.6
[0.7.5]: https://github.com/andreaiannarone/cc-profiles/compare/v0.7.4...v0.7.5
[0.7.4]: https://github.com/andreaiannarone/cc-profiles/compare/v0.7.3...v0.7.4
[0.7.3]: https://github.com/andreaiannarone/cc-profiles/compare/v0.7.2...v0.7.3
[0.7.2]: https://github.com/andreaiannarone/cc-profiles/compare/v0.7.1...v0.7.2
[0.7.1]: https://github.com/andreaiannarone/cc-profiles/compare/v0.7.0...v0.7.1
[0.7.0]: https://github.com/andreaiannarone/cc-profiles/compare/v0.6.9...v0.7.0
[0.6.9]: https://github.com/andreaiannarone/cc-profiles/compare/v0.6.8...v0.6.9
[0.6.8]: https://github.com/andreaiannarone/cc-profiles/compare/v0.6.7...v0.6.8
[0.6.7]: https://github.com/andreaiannarone/cc-profiles/compare/v0.6.6...v0.6.7
[0.6.6]: https://github.com/andreaiannarone/cc-profiles/compare/v0.6.5...v0.6.6
[0.6.5]: https://github.com/andreaiannarone/cc-profiles/compare/v0.6.4...v0.6.5
[0.6.4]: https://github.com/andreaiannarone/cc-profiles/compare/v0.6.3...v0.6.4
[0.6.3]: https://github.com/andreaiannarone/cc-profiles/compare/v0.6.2...v0.6.3
[0.6.2]: https://github.com/andreaiannarone/cc-profiles/compare/v0.6.1...v0.6.2
[0.6.1]: https://github.com/andreaiannarone/cc-profiles/compare/v0.6.0...v0.6.1
[0.6.0]: https://github.com/andreaiannarone/cc-profiles/compare/v0.5.9...v0.6.0
[0.5.9]: https://github.com/andreaiannarone/cc-profiles/compare/v0.5.8...v0.5.9
[0.5.8]: https://github.com/andreaiannarone/cc-profiles/compare/v0.5.7...v0.5.8
[0.5.7]: https://github.com/andreaiannarone/cc-profiles/compare/v0.5.6...v0.5.7
[0.5.6]: https://github.com/andreaiannarone/cc-profiles/compare/v0.5.5...v0.5.6
[0.5.5]: https://github.com/andreaiannarone/cc-profiles/compare/v0.5.4...v0.5.5
[0.5.4]: https://github.com/andreaiannarone/cc-profiles/compare/v0.5.3...v0.5.4
[0.5.3]: https://github.com/andreaiannarone/cc-profiles/compare/v0.5.2...v0.5.3
[0.5.2]: https://github.com/andreaiannarone/cc-profiles/compare/v0.5.1...v0.5.2
[0.5.1]: https://github.com/andreaiannarone/cc-profiles/compare/v0.5.0...v0.5.1
[0.5.0]: https://github.com/andreaiannarone/cc-profiles/compare/v0.4.9...v0.5.0
[0.4.9]: https://github.com/andreaiannarone/cc-profiles/compare/v0.4.8...v0.4.9
[0.4.8]: https://github.com/andreaiannarone/cc-profiles/compare/v0.4.7...v0.4.8
[0.4.7]: https://github.com/andreaiannarone/cc-profiles/compare/v0.4.6...v0.4.7
[0.4.6]: https://github.com/andreaiannarone/cc-profiles/compare/v0.4.5...v0.4.6
[0.4.5]: https://github.com/andreaiannarone/cc-profiles/compare/v0.4.4...v0.4.5
[0.4.4]: https://github.com/andreaiannarone/cc-profiles/compare/v0.4.3...v0.4.4
[0.4.3]: https://github.com/andreaiannarone/cc-profiles/compare/v0.4.2...v0.4.3
[0.4.2]: https://github.com/andreaiannarone/cc-profiles/compare/v0.4.1...v0.4.2
[0.4.1]: https://github.com/andreaiannarone/cc-profiles/compare/v0.4.0...v0.4.1
[0.4.0]: https://github.com/andreaiannarone/cc-profiles/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/andreaiannarone/cc-profiles/compare/v0.2.2...v0.3.0
[0.2.2]: https://github.com/andreaiannarone/cc-profiles/compare/v0.2.1...v0.2.2
[0.2.1]: https://github.com/andreaiannarone/cc-profiles/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/andreaiannarone/cc-profiles/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/andreaiannarone/cc-profiles/releases/tag/v0.1.0
