# DESIGN.md

The visual system of the cc-profiles UI (`src/cc_profiles/static/`: `index.html`, `app.css` and the scripts). Read it before adding or changing anything in the interface.

## Principles

1. **A tool, not a showcase.** People open the app to fix something, so density is high, hierarchy is clear and nothing is decorative. Color carries information; it is not there to look nice.
2. **Every action that writes says what it will do, and friction grows with the stakes.** Assigning takes one click, moving takes a confirmation, deleting a profile requires typing its name. Confirmations give concrete numbers ("3 conversations, 2 memories") and say where data goes ("anything the target already has goes to the backup").
3. **Problems before lists.** The Projects tab opens on *Needs attention*, and every row with a problem has exactly one primary button that fixes it.
4. **No dead ends.** Every operation reports its result in a toast with **Undo** (the backup's path in its tooltip). Empty states say why they are empty.

## Color

All colors are custom properties, defined per theme on `[data-theme="<id>"]`: on `<html>` for the page, and on any element that shows a theme in its own colors (the previews in the theme picker). **Light** is the base, on `:root` too; **Dark** redefines every property under `[data-theme="dark"]` and again under `@media (prefers-color-scheme: dark)` for `data-theme="system"`, which follows the system's appearance live: keep the two dark blocks identical. The other themes start from one of the two and change only what they need: **Catppuccin Latte**, **Solarized Light** and **Vellum** (light) set the surfaces, text, accent and `--ok`; **Monokai** (dark) also `--warn`, `--err` and their soft backgrounds. The theme is **dark by default**; the picker in the About panel sets `data-theme` and remembers the choice in `localStorage`; a tiny script in `<head>` applies it before the first paint, and holds the list of theme ids (keep it in step with `THEME_GROUPS` in `settings.js`). Do not hard-code colors outside these properties, except the white text of error toasts, the white knob of switches, and the two panes that imitate a dark terminal in every theme: the status line preview (`.slpreview`: its background and the 8 ANSI colors) and the output of installs and updates (`pre.log`). Placeholders use `--muted` (`::placeholder`), never the browser's grey, which is under 4.5:1 on `--field`.

| Property | Light | Dark | Use |
|---|---|---|---|
| `--bg` | `#f6f8fa` | `#06080b` | page background (cool grey, not pure white) |
| `--panel` | `#ffffff` | `#11151a` | cards, tables, modals |
| `--field` | `#f6f8fa` | `#0d1117` | text fields, text areas and dropdowns: a shade apart from the cards they sit on |
| `--panel-2` | `#eff2f5` | `#1b2026` | table headers, hover, options in modals |
| `--btn` / `--btn-hover` | `#eaeef2` / `#f3f5f7` | `#1b2026` / `#242a32` | secondary buttons: a shade apart from the cards, so they stand out from them; lighter on hover in both themes |
| `--line` | `#d1d9e0` | `#333940` | borders and separators |
| `--text` | `#1f2328` | `#f0f6fc` | main text; also the background of active chips and segments |
| `--muted` | `#59636e` | `#9198a1` | secondary text, counts, labels |
| `--faint` | `#818b98` | `#656c76` | hover borders |
| `--accent` / `--accent-soft` | `#0969da` / `#ddf4ff` | `#4493f8` / `#121d2f` | active tab, focus, links, switches that are on, selection (primary buttons use `--logo`) |
| `--p0` … `--p5` (+ `-soft`) | green, blue, pink, teal, indigo, cyan | lighter versions | profile badges, assigned by the profile's position in the config |
| `--shared` / `--shared-soft` | `#6d28d9` / `#ede5fb` | `#c4a5ff` / `#2a2140` | the "All profiles" badge |
| `--ok` | `#15803d` | `#4ade80` | passed checks, "✓ all good" |
| `--warn` / `--warn-soft` | `#7a45d6` / `#f3edfd` | `#ab7df8` / `#271f3d` | fixable problems, plan limits from 15 points under **Warn at** (75 % with the default 90 %; "session open" is grey: it is news, not a problem) |
| `--err` / `--err-soft` | `#b91c1c` / `#fbe3e3` | `#f87171` / `#3d1a1a` | errors, missing folders, destructive actions, tab counters |
| `--logo` / `--logo-back` / `--logo-eye` | `#0969da` / `#9ecbff` / `#ffffff` | `#0969da` / `#1f4f8f` / `#ffffff` | the two pixel mascots next to the page title and in loading panels, the primary buttons and switches (same colors as `docs/assets/logo.svg`, set in `mascot.py`) |

The four themes besides Light and Dark take their colors from the original palettes (Catppuccin Latte's Mantle, Base, Crust, Text and Subtext1; Solarized's base3 and base2 with base02 text; Monokai's background, foreground, cyan, green, purple and pink), adjusted where a text fell under 4.5:1: Latte's and Solarized's blue darker, `--ok` darker on the cream backgrounds, Monokai's pink and purple lighter, Solarized's text base02 instead of its body text base00 (4.1:1). Every text color passes on `--bg`, `--panel`, `--panel-2` and `--field`, and on its soft background. A new theme gets the same check before it ships, and joins the parametrized axe test in `tests/test_ui.py`.

Rules:
- **Blue `--accent` is reserved for action.** Do not use it for states or badges: if something is blue, it can be clicked, it is the current selection, or it is what the blue button next to it acts on (the new version that **Update** installs).
- **Profiles get colors by position.** The first profile in the config is `b-p0`, the second `b-p1`, and so on, wrapping after six. Never tie a color to a profile id.
- **State is never conveyed by color alone.** There is always text ("folder not found on disk") or an icon (✓ ! ✕) as well.

## Typography

- **UI text**: `-apple-system, BlinkMacSystemFont, "Inter", "Segoe UI", sans-serif`, 14px, line height 1.45. System fonts only, so the app works offline and loads nothing from the internet.
- **Paths, commands, file names**: `--mono` (`ui-monospace, "SF Mono", Menlo, monospace`), 12–12.5px. Anything a user might type or search for in a terminal is monospace (`<code>` or `.mono`).
- **Scale**: page title 20px · card and modal titles 15–16px · body 14px · secondary 12.5–13px · badges and meta 11.5–12px.
- **Weights**: 400 body; 550 tabs, buttons and table headers; 600–650 titles and badges.
- **Numbers**: `font-variant-numeric: tabular-nums` on counts and tables, so columns line up.

## Space and shape

- The container spans the full window width, with 24px at the top and 28px at the sides (16px below 820px).
- 12–16px between cards; 14–16px inside cards, 9–12px inside table cells.
- Radii: `--radius` 10px for cards and tables, 12px for modals, 8px for buttons, inputs and chips, `99px` for badges and switches.
- Shadows only for things that float above the page: modals, toasts, the drawer and the switch knob. Cards only have a border.

## Components

| Component | Class | Notes |
|---|---|---|
| Profile card | `.pcard` | name and badge, monospace meta line, three big numbers; `.live` for "session open". `.pcard.add` is the dashed "+ New profile" variant |
| Navigation | `nav.tabs#tabs` > `.tabrow`, `.more` | an underline nav like GitHub's, under the profile cards: each tab is a 16px stroke icon (`.ti`) plus its name, muted until hovered (a `--panel-2` rounded background) or active (full text color and a 2px blue underline on the nav's bottom line). Tabs that do not fit move, in order, into the **More** menu (`#moremenu`); the active tab always stays in the row, More is underlined when the active tab is in it, and a red dot marks it when a tab inside has a counter. Tab buttons keep `data-tab` and get `aria-current="page"` when active; a red `.count` shows the number of problems |
| Keyboard shortcuts | `#keys-btn`, `showKeys()` | `/` search, `g` + letter for a tab, `?` the list in a modal. Ignored while typing in a field or with a modal or drawer open. The header button is hidden on touch screens (`hover: none`) |
| Filters | `.chip` / `.chip.on` | the active chip is inverted (background `--text`) |
| Buttons | `.btn` | on a `--panel-2` row (the options of Manage project, `.modal .opt`) a button takes `--panel`, since `--btn` is that row's colour in the dark theme; `.primary` (the logo's blue `--logo` with `--logo-eye` text in both themes, at most one per row or modal), `.danger` (red text), `.small` |
| Badges | `.badge` + `.b-p0`…`.b-p5`, `.b-shared`, `.b-none`, `.b-default`, `.b-warn`, `.b-err` | always short text, never an icon alone; `.b-default` (outlined) marks a setting left at its default. Never fade a badge with `opacity`: it breaks contrast |
| Table | `.table > table` | header on `--panel-2`; paths in `td.path` (monospace, wrap anywhere); actions aligned right |
| Side list | `.side` + `.plist` | scrolls on its own (max 62vh); the selected item is like the selected segment: `--text` background, `--bg` text |
| Memory card | `.mcard` / `.mcard.on` | focusable; a text-colored border while open in the editor (the focus ring is blue) |
| Editor | `.editor` | monospace textarea; actions at the bottom right: Delete · Move… · **Save** |
| Switch | `.switch` | hidden checkbox plus a `span`; on = `--logo`, the mascot's blue like the primary buttons. Changes always go through a confirmation and flip back if cancelled |
| Health check | `.check.ok` `.warn` `.error` | ✓ ! ✕ icon in a 16px column |
| Modal | `modal({ title, sub, body, actions })` | closes with Esc, a click outside, or Cancel; the first field gets focus; actions without a `label` do not appear in the footer |
| Typed confirmation | "Type *Name* to confirm" field | only for the biggest operations (deleting a profile): the button stays disabled until the text matches |
| Plan preview | `planDetails(items, to)` → `<details>` with `ul.plan` | "Show the N files and folders it touches", one line per item with its action; `li.conflict` in violet. Used by move, delete profile, share and separate |
| Apply to all | `applyAll(title, preview, intro, okLabel, post)` | confirmation listing the profiles that change (with the old → new detail) and the ones skipped with the reason; says that one Restore undoes it all |
| Danger box | `.danger-box` | red border and background, for a risk to read before confirming (e.g. an open session) |
| Notice | `.notice` | a bar above the profiles for a system-level state (Claude Code missing, installing, not in `PATH`) |
| Drawer | `.drawer` | right side panel for the About information; sticky header with Refresh and Close |
| Setting row | `.srow` | three columns: name and help · input with a badge for the file it comes from (`settings.local.json` in violet, because it wins) and × · the other profiles' values with *copy*. A changed row gets `.changed` (a blue bar on the left); nothing is saved until the bar below |
| Save bar | `.savebar#gen-bar` | sticky at the bottom of Settings → General while there are unsaved changes: "N unsaved changes" with **Cancel** and **Save changes**, which saves them all in one backup |
| Small segmented control | `.seg.small` | as tall as a `.btn.small`, for a choice that sits among small buttons (Plan limits in About) |
| Theme picker | `.tpick`, `themePicker()`, `bindTheme()` | About → Theme: a button (`.tbtn`) with the current theme's preview and name, and a `role="menu"` (`.tmenu`) of `menuitemradio`s: System (Light and Dark previews side by side), then a *Light* and a *Dark* group, each item with its preview and a check on the current one. A preview (`.tchip`) is the theme's `--panel` with "Aa" in its `--text` and a dot of its `--accent`, drawn by putting `data-theme` on the chip itself. ↑↓, Home and End move, Enter picks, Esc closes the menu only (not the panel), a click outside closes it; it opens upward when the panel has no room below |
| Status line editor | `.slpresets`, `.slgrid`, `.slparts`, `.slpreview`, `.slopts`, `.slsep` | a row of preset `.chip`s (the one matching the draft is `.on`; a click fills the draft, never saves); a list of pieces (grip, checkbox, brackets select, sample, ↑↓) in line order, ticked ones first; side controls as `.seg` (separator, brackets for all, rate limits); a terminal-like preview rendering the script's ANSI colors; *Save status line* enabled only with changes |
| Section | `.sec` | header with title, explanation and `.shared-note` if the file is shared |
| Usage chart | `.uchart`, `usageChart(daily)` | inline SVG bars, one `g.day` per day with a `<title>` tooltip and an `aria-label` summary on the `svg`; segments use `--p1` (output), `--p3` (input and cache write) and `--faint` (cache read), with a legend, never the accent. Summary numbers are `.ucard`s |
| Changes drawer | `.drawer.wide`, `showChanges(name, trigger)` | Backups → *Show changes*: a wider drawer with the steps in plain words and one `details.chg` per copied file; `pre.diff` lines are `.a` (added, `--ok` mixed into `--panel`), `.d` (removed, `--err-soft`), `.h` (hunk, `--panel-2`), always with the `+`/`-` prefix so color is not the only cue |
| Download | `download(path, fallback)` | fetches with the token and saves the Blob under the server's file name: profile export, usage CSV |
| New version | `.iconbtn.has-update`, `#ab-update.update-on` | when the daily check finds a new cc-profiles: a dot on the About button and the About panel's **Update** button (next to Refresh; grey and disabled otherwise) in `--logo`, the mascot's blue, with `--logo-eye` text (white, 5.19:1). The version is written in the panel's cc-profiles card, not on the button, the new number in `--accent` (`.newver`) |
| Toast | `toast(msg, sub, err, action)` | bottom right, 480px wide, 3.5 s (6 s for errors, 7 s with an action), paused while the pointer or the focus is on it. A panel lifted off the page (`--panel`, `--line`, radius 12px, a deep shadow; errors `--err-soft` with an `--err` border), everything centered on one axis: an 18px icon (a check, or `!` in `--err` for errors), the message at 14px, `sub` under it in `--muted`, the action as a solid button in inverted colors (`--text` background, `--bg` text), then a borderless close button (× in `--muted`, 28px). `run()` gives every operation with a backup an **Undo** (its accessible name and tooltip say what it undoes, the message's tooltip gives the backup's path) that restores it (`undoBackup()`, then `reloadTab()`); only the last one has Undo. Slides in over 0.18 s, not with reduced motion; `role="status"` or `alert` |
| Loading | `LOADER` (`.spinner.loader`), `.spinner` | a panel that loads (an `.empty` state, the restart dialog, the Claude Code install notice) shows `LOADER`: the header's logo, its two mascots hopping in turn by whole pixels. Small inline waits (a status next to a button) keep the round `.spinner`. Always with a sentence about what we are waiting for when the wait is long |

## Writing

- **English, sentence case**: "New profile", not "New Profile".
- **Describe and ask**: "Moved to Work: 3 conversations", "Move to Work?". No "we", no "please".
- **Buttons name the action**, never "OK": *Move*, *Relink*, *Restore*, *Delete permanently*. Modals always have *Cancel*.
- **Concrete numbers instead of adjectives**: "1 conversation, 3 memories", not "some data". Use `plural()` so that 1 is singular.
- **Say where data goes**: "goes to the backup", "kept in the backup", "cannot be restored afterwards".
- No emoji, except ✓ for completion.
- An ellipsis (…) ends a label only when the button opens a modal that asks for more: *Relink…*, *Move…*, *Assign…*.

## Accessibility and behavior

- Visible focus everywhere: a 2px `--accent` outline.
- Modals and the drawer have `role="dialog"`, `aria-modal="true"` and a label; Tab and Shift+Tab stay inside them (`trapTab()`), Esc closes them and focus returns to the trigger (`refocus()`, which finds it again by its `data-*` if the list was drawn again).
- Inputs without a visible label have an `aria-label`.
- Search fields keep the caret position when the list re-renders.
- Contrast: main and secondary text pass WCAG AA (4.5:1) on `--bg` and `--panel` in every theme. Primary buttons are `--logo-eye` on `--logo` (white, 5.19:1 in both themes), and on hover on `--logo` mixed 85% with black (`#0859b9`, 6.69:1). Profile badges measure, light/dark: p0 4.7/7.4, p1 5.6/6.9, p2 4.9/8.4, p3 4.6/9.1, p4 6.4/7.7, p5 6.0/9.8, shared 5.8/7.3. Measure every new color in every theme before using it.
- `prefers-reduced-motion` disables the drawer's slide-in and the mascots' hops and blink (the header logo stays still, `LOADER` only fades in and out).
- The mascot is a round sprout with two small leaves on a short stem, blue with white eyes, drawn once in `src/cc_profiles/mascot.py`: `scripts/make_logo.py` writes the header and docs-site SVGs, `docs/assets/*.svg` and the plugin icon from it, and the favicons and app icons are drawn from it at run time. Never edit those files by hand; a test checks they match. It replaced an orange creature the plugin directory took for Claude's logo: keep the mascot away from Claude's orange and shapes.
- The header logo hops and blinks once when the page opens. Each time the pointer reaches the title it makes the next of five gestures, in turn: blink twice, look at each other, wiggle the leaves, peek (the back mascot slips behind the front one and pops up), jump together. Never in a loop. The SVG groups each mascot (`g.m-back`, `g.m-front`), marks the leaves `.lg-leaf`, and has body-colored pixels under the eyes, so an eye that moves or closes never leaves a hole. Both mascots are whole: the one behind is the front one's drawing in `--logo-back`, moved 6 pixels right and 2 up (`translate(42 -14)`). Under each, `g.lg-e` repeats its pixels as a 1-pixel border (a 14-unit stroke, square corners) of `--logo-edge`, the background (`--bg`, `--panel` in a modal, `--warn-soft` in the install notice). That border is the gap between them: at rest the logo is pixel for pixel the original drawing, and when they move the one behind is never cut.
- Landmarks: one `header`, `nav` labelled *Sections*, `main`; the profile cards are a labelled `section`.
- Headings never skip a level: the page title is the only `h1`; section titles inside a tab are `h2` and their groups `h3`, sized by class so the level does not change the look; modals and the About panel start at `h2`.
- `tests/test_ui.py` runs axe-core on every tab, the shortcuts dialog, the About panel, the theme menu and phone width, in every theme, and fails on *serious* or *critical* violations, and on `heading-order` at any impact.

## Responsive

The navigation needs no breakpoint: it measures itself and moves what does not fit into **More** (see *Navigation*), so nothing scrolls sideways even at 375px.

At **820px** the memories grid becomes one column, search fields go full width, settings rows and permission columns stack, and tables scroll horizontally inside their container (the page itself never does), except the two that matter most: the Projects table (`.ptable`) becomes one card per project (path, counts per profile, status, then the buttons on their own row) and backup rows put their buttons under the title. Health cards adapt by themselves with `grid-template-columns: repeat(auto-fit, minmax(…))`.

At **560px** the profile cards go two by two and keep only the name, the badge and the three numbers, with short labels (`.s`: conv., proj., mem.; the long ones stay for screen readers).
