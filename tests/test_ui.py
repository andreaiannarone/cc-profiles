"""Browser smoke test: open every tab of the real page in Chromium and fail on JavaScript
errors, Content-Security-Policy violations or a tab stuck loading.

Needs the ui extra and a browser: pip install -e ".[ui]" && python -m playwright install chromium.
Skipped when Playwright is not installed, so the main suite keeps running without it."""
import re
import importlib.util
import json
import os
import shutil
import subprocess
import sys

import pytest

from conftest import App, FakeHome, ROOT

sync_api = pytest.importorskip("playwright.sync_api")


@pytest.fixture
def page_on_sandbox(tmp_path):
    root = tmp_path / "sandbox"
    subprocess.run([sys.executable, str(ROOT / ".claude" / "skills" / "sandbox" / "make_home.py"), str(root)],
                   check=True, capture_output=True)
    fake_app = tmp_path / "cc-profiles-app"  # the Mac app's program, only copied (About → Add Mac app)
    fake_app.write_text("#!/bin/sh\n")
    fake_gh = tmp_path / "gh"  # gh "installed": the test servers never see the computer's own
    fake_gh.write_text("#!/bin/sh\nexit 1\n")
    fake_gh.chmod(0o755)
    (root / "Applications" / "iTerm.app").mkdir(parents=True)  # Open in iTerm, without opening it
    app = App(FakeHome(root), {"CC_PROFILES_APP_BINARY": str(fake_app), "CC_PROFILES_GH_BINARY": str(fake_gh),
                               "CC_PROFILES_TERMINAL_DRYRUN": "1",
                               "CC_PROFILES_TERMINAL_PLATFORM": "darwin",
                               "CC_PROFILES_USAGE_URL": (root / ".sandbox-claude-ai-usage.json").as_uri()})
    errors = []
    with sync_api.sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as e:  # noqa: BLE001 - no browser downloaded
            app.stop()
            pytest.skip(f"Chromium is not installed for Playwright: {e}")
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.on("pageerror", lambda e: errors.append(f"page error: {e}"))
        page.on("console", lambda m: m.type == "error" and errors.append(f"console: {m.text}"))
        # a request the server dropped (a reset under load) shows here instead of as a bare timeout
        page.on("requestfailed", lambda r: errors.append(f"request failed: {r.url} {r.failure}"))
        page.goto(app.base + "/")
        page.wait_for_selector(".pcard")
        try:
            yield page, errors
        finally:
            print(*errors, sep="\n")  # shown when the test fails, even by a timeout before its assert
            browser.close()
            app.stop()


def test_every_tab_renders_without_errors(page_on_sandbox):
    page, errors = page_on_sandbox
    tabs = page.eval_on_selector_all("#tabs button[data-tab]", "bs => bs.map(b => b.dataset.tab)")
    assert len(tabs) >= 8
    for tab in tabs:
        page.click(f'#tabs button[data-tab="{tab}"]')
        # a tab is done when it shows content and no spinner is left
        page.wait_for_function("() => { const m = document.querySelector('#main');"
                               " return m.children.length && !m.querySelector('.spinner'); }", timeout=10000)
        assert page.inner_text("#main").strip(), f"tab {tab} is empty"
    assert errors == []


def test_theme_and_about_panels_open(page_on_sandbox):
    page, errors = page_on_sandbox
    page.click("#about-btn")
    page.wait_for_selector("#upd-check", timeout=15000)
    assert page.get_attribute("html", "data-theme") == "dark"  # dark until another choice
    # the theme is picked in the About panel: a button with the current one, and a menu of them all
    assert page.inner_text("#ab-theme-btn") == "Dark" and page.is_hidden("#ab-theme .tmenu")
    page.click("#ab-theme-btn")
    assert page.get_attribute("#ab-theme-btn", "aria-expanded") == "true"
    names = "els => els.map(e => e.textContent.trim())"
    assert page.eval_on_selector_all("#ab-theme [role=menuitemradio] .tlab", names) == ["System", "Light", "Dark"]
    assert page.evaluate("document.activeElement.dataset.themeSet") == "dark"  # the current one has the focus
    assert page.get_attribute('#ab-theme [data-theme-set="dark"]', "aria-checked") == "true"
    # each preview shows its theme's own colors, whatever the page's
    chip = "k => getComputedStyle(document.querySelector(`#ab-theme .tmenu .tchip[data-theme='${k}']`)).backgroundColor"
    assert page.evaluate(chip, "light") == "rgb(255, 255, 255)" and page.evaluate(chip, "dark") == "rgb(17, 21, 26)"
    page.keyboard.press("ArrowUp")  # Light
    page.keyboard.press("Enter")
    assert page.get_attribute("html", "data-theme") == "light" and page.is_hidden("#ab-theme .tmenu")
    assert page.evaluate("document.activeElement.id") == "ab-theme-btn" and page.inner_text("#ab-theme-btn") == "Light"
    assert page.evaluate("getComputedStyle(document.body).backgroundColor") == "rgb(246, 248, 250)"
    page.click("#ab-theme-btn")
    page.keyboard.press("Escape")  # closes the menu, not the About panel
    assert page.is_hidden("#ab-theme .tmenu") and page.is_visible(".drawer")
    page.click("#ab-theme-btn")
    page.click('#ab-theme [data-theme-set="dark"]')
    assert page.get_attribute("html", "data-theme") == "dark"
    assert page.get_attribute('#ab-theme [data-theme-set="dark"]', "aria-checked") == "true"
    assert page.get_attribute('#ab-theme [data-theme-set="light"]', "aria-checked") == "false"
    page.click("#ab-theme-btn")
    page.click(".drawer h2")  # a click elsewhere closes it
    assert page.is_hidden("#ab-theme .tmenu")
    # System follows the system's appearance, live (prefers-color-scheme)
    page.click("#ab-theme-btn")
    page.click('#ab-theme [data-theme-set="system"]')
    assert page.get_attribute("html", "data-theme") == "system"
    bg = lambda: page.evaluate("getComputedStyle(document.body).backgroundColor")
    page.emulate_media(color_scheme="light")
    light = bg()
    page.emulate_media(color_scheme="dark")
    assert bg() != light
    reload(page, errors)
    assert page.get_attribute("html", "data-theme") == "system"  # kept, and set before the page draws
    page.click("#about-btn")
    page.click("#ab-theme-btn")
    page.click('#ab-theme [data-theme-set="dark"]')
    assert page.get_attribute("html", "data-theme") == "dark"
    assert "cc-profiles" in page.inner_text(".drawer")
    page.wait_for_selector("#mac-app-add")
    assert "a window of its own" in page.inner_text("#mac-app")
    page.click("#mac-app-add")  # Add Mac app
    page.wait_for_selector("#mac-app .okmark")
    assert "~/Applications/cc-profiles.app" in page.inner_text("#mac-app")
    assert page.query_selector("#mac-app-add") is None
    link = page.locator('.drawer a[href="https://andreaiannarone.com"]')
    assert link.inner_text() == "Andrea Iannarone" and link.get_attribute("rel") == "noopener"
    assert link.get_attribute("target") == "_blank" and "© 2026" in page.inner_text(".drawer")
    assert errors == []


def test_new_profile_on_another_computer(page_on_sandbox):
    """New profile → On another computer (SSH): the same dialog adds a remote machine, which shows
    under Your profiles; Add remote machine there opens it already set to SSH."""
    page, errors = page_on_sandbox
    open_tab(page, "profiles")
    page.click("button.primary[data-newprofile]")
    page.wait_for_selector("#np-where")
    assert page.evaluate("document.activeElement.id") == "np-label" and page.is_hidden("#np-remote")
    page.click('[data-npwhere="remote"]')
    assert page.evaluate("document.activeElement.id") == "r-label" and page.is_hidden("#np-local")
    assert page.inner_text('.modal .foot [data-i="0"]') == "Add remote machine"
    page.fill("#r-label", "Station")
    assert page.input_value("#r-cmd") == "claude-station"
    page.fill("#r-host", "me@station.local")
    page.click('.modal .foot [data-i="0"]')
    page.wait_for_selector('.prow:has([data-rcheck]) :text("claude-station-paste")')
    page.click("#r-add")
    page.wait_for_selector("#np-where")
    assert page.is_hidden("#np-local") and page.evaluate("document.activeElement.id") == "r-label"
    page.click(".modal [data-close]")
    assert errors == []


def test_new_profile_from_a_template_offers_sharing(page_on_sandbox):
    page, errors = page_on_sandbox
    page.evaluate('api("/api/templates/save", { profile: "default", name: "Base" })')
    page.click("[data-newprofile]")
    page.wait_for_selector("#np-label")
    shared = 'input[name="share"]'
    assert page.eval_on_selector_all(shared + ":checked", "cs => cs.map(c => c.value)") == ["skills", "plugins"]
    page.check('input[name="base"][value="template:Base"]')
    assert page.is_visible("#np-share") and page.is_visible("#np-tpl")
    assert page.eval_on_selector_all(shared + ":checked", "cs => cs.map(c => c.value)") == ["plugins"]
    assert "Plugins are never in a template" in page.inner_text("#np-tpl")
    page.check(shared + '[value="skills"]')
    assert "skills: shared with Default, the template's" in page.inner_text("#np-tpl")
    assert "skills are not copied" in page.inner_text("#np-tpl")
    page.check('input[name="base"][value=""]')
    assert page.is_hidden("#np-tpl") and page.is_checked(shared + '[value="skills"]'), "a choice made by hand stays"
    cancel(page)
    assert errors == []


def reload(page, errors):
    """Reload the page. A request still under way is cut short by the browser (net::ERR_ABORTED):
    expected, not an error. With pytest -n the server can still be answering, say, /api/claude/status."""
    n = len(errors)
    page.reload()
    errors[n:] = [e for e in errors[n:] if not e.endswith(" net::ERR_ABORTED")]


def open_tab(page, tab):
    if not page.is_visible(f'#tabs button[data-tab="{tab}"]'):  # in the More menu on narrow screens
        page.click("#tabs-more")
    page.click(f'#tabs button[data-tab="{tab}"]')
    page.wait_for_function("() => { const m = document.querySelector('#main');"
                           " return m.children.length && !m.querySelector('.spinner'); }", timeout=10000)


def test_tabs_that_do_not_fit_go_into_the_more_menu(page_on_sandbox):
    page, errors = page_on_sandbox
    assert not page.is_visible("#tabs-more")  # 1440px: every tab fits
    page.set_viewport_size({"width": 375, "height": 800})
    page.wait_for_selector("#tabs-more")
    row = lambda: page.eval_on_selector_all(".tabrow button", "bs => bs.map(b => b.dataset.tab)")
    assert row()[0] == "projects" and "settings" not in row()
    page.click("#tabs-more")
    page.click('#moremenu button[data-tab="health"]')
    page.wait_for_selector('.tabrow button[data-tab="health"].on')  # the active tab moves into the row
    assert page.is_hidden("#moremenu") and page.get_attribute("#tabs-more", "aria-expanded") == "false"
    assert page.evaluate("document.documentElement.scrollWidth") <= 375  # nothing scrolls sideways
    page.set_viewport_size({"width": 1440, "height": 900})
    page.wait_for_selector("#tabs-more", state="hidden")
    assert len(row()) == 15
    assert errors == []


def test_keyboard_shortcuts(page_on_sandbox):
    page, errors = page_on_sandbox
    page.keyboard.press("g")
    page.keyboard.press("h")
    page.wait_for_selector('#tabs button[data-tab="health"].on')
    page.keyboard.press("g")
    page.keyboard.press("x")
    page.wait_for_selector('#tabs button[data-tab="mcp"][aria-current="page"]')
    page.keyboard.press("?")
    page.wait_for_selector('.modal[aria-label="Keyboard shortcuts"]')
    page.keyboard.press("g")  # ignored while a dialog is open
    page.keyboard.press("p")
    assert page.get_attribute('#tabs button[data-tab="mcp"]', "class") == "on"
    page.keyboard.press("Escape")
    assert page.query_selector(".modal-bg") is None
    page.keyboard.press("/")
    assert page.evaluate("document.activeElement.id") == "gsearch"
    page.keyboard.type("gp")  # typing in a field is not a shortcut
    assert page.get_attribute('#tabs button[data-tab="mcp"]', "class") == "on"
    assert errors == []


def test_usage_tab(page_on_sandbox):
    page, errors = page_on_sandbox
    page.keyboard.press("g")
    page.keyboard.press("u")
    page.wait_for_selector('#tabs button[data-tab="usage"][aria-current="page"]')
    page.wait_for_selector(".uchart svg g.day")
    assert page.eval_on_selector_all(".uchart:not(.qchart) g.day", "gs => gs.length") == 30
    assert "estimate" in page.inner_text("#main") and "not billed per token" in page.inner_text("#main")
    assert page.query_selector("text=Profiles") is not None  # per-profile table with All profiles
    # the plan's weekly limit, recorded when the page checked the limits at start: today's bar, 81 %, orange
    page.wait_for_selector(".qchart rect.bar")
    assert "Sam Example" in page.inner_text(".qchart") and "highest 81%" in page.inner_text(".qchart")
    assert page.eval_on_selector_all(".qchart rect.bar", "rs => rs.map(r => r.getAttribute('class'))") == ["bar q-mid"]
    page.click('[data-udays="7"]')
    page.wait_for_function("() => document.querySelectorAll('.uchart:not(.qchart) g.day').length === 7")
    assert page.get_attribute('[data-udays="7"]', "aria-pressed") == "true"
    page.click('[data-uprof="work"]')
    page.wait_for_selector('[data-uprof="work"].on')
    page.wait_for_selector(".uchart svg")
    assert "~/code/work/api" in page.inner_text("#main")  # work, last 7 days
    assert "~/code/personal/blog" not in page.inner_text("#main")
    page.click('[data-udays="14"]')
    page.wait_for_function("() => document.querySelectorAll('.uchart:not(.qchart) g.day').length === 14")
    assert page.evaluate("document.documentElement.scrollWidth") <= 1440
    assert errors == []


# Rules that fail the test at any impact: headings that skip a level (h1 then h3) are only
# "moderate" for axe, but they break navigating the page by headings.
AXE_ALWAYS = {"heading-order"}


def axe_violations(page):
    """Serious and critical axe-core violations on the page as it is now, plus AXE_ALWAYS."""
    from axe_playwright_python.sync_playwright import Axe
    res = Axe().run(page, options={"resultTypes": ["violations"]}).response
    return [f"{v['id']} ({v['impact']}): {v['help']} at " + ", ".join(str(n["target"]) for n in v["nodes"][:4])
            for v in res["violations"] if v["impact"] in ("serious", "critical") or v["id"] in AXE_ALWAYS]


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_no_serious_accessibility_violations(page_on_sandbox, theme):
    pytest.importorskip("axe_playwright_python")
    page, errors = page_on_sandbox
    page.evaluate(f"setTheme('{theme}')")
    found = {}
    for tab in page.eval_on_selector_all("#tabs button[data-tab]", "bs => bs.map(b => b.dataset.tab)"):
        open_tab(page, tab)
        found[tab] = axe_violations(page)
    page.keyboard.press("?")
    page.wait_for_selector(".modal")
    found["shortcuts dialog"] = axe_violations(page)
    page.keyboard.press("Escape")
    page.click("#about-btn")
    page.wait_for_selector("#upd-check", timeout=15000)
    # the panel slides in fading from transparent: measure contrast once it has landed
    page.wait_for_function("() => document.querySelector('.drawer').getAnimations().every(a => a.playState === 'finished')")
    found["about panel"] = axe_violations(page)
    page.click("#ab-theme-btn")
    found["theme menu"] = axe_violations(page)
    page.keyboard.press("Escape")  # the menu
    page.keyboard.press("Escape")  # the panel
    page.set_viewport_size({"width": 375, "height": 800})
    page.wait_for_selector("#tabs-more")  # the row has made room for the More menu
    open_tab(page, "health")
    found["phone width"] = axe_violations(page)
    found = {t: v for t, v in found.items() if v}
    assert found == {}, "\n".join(f"{t}: {x}" for t, vs in found.items() for x in vs)


def test_projects_and_backups_fit_a_phone(page_on_sandbox):
    """At 390 px: no sideways scroll, every project and backup button inside the screen, short card labels."""
    page, errors = page_on_sandbox
    page.set_viewport_size({"width": 390, "height": 844})
    inside = """sel => [...document.querySelectorAll(sel)].every(b => { const r = b.getBoundingClientRect();
        return r.left >= 0 && r.right <= innerWidth; })"""
    open_tab(page, "projects")
    page.wait_for_selector(".ptable td.acts button")
    assert page.evaluate("document.documentElement.scrollWidth") <= 390
    assert page.evaluate(inside, ".ptable td.acts button")
    assert page.is_visible(".pcard .nums .s")  # the long label stays, 1 px wide, for screen readers
    assert page.evaluate("document.querySelector('.pcard .nums .l').getBoundingClientRect().width") <= 1
    page.evaluate("async () => { await api('/api/settings/fields', {profile: 'default', values: {language: 'Italiano'}}); }")
    open_tab(page, "backups")
    page.wait_for_selector(".bk .acts button")
    assert page.evaluate("document.documentElement.scrollWidth") <= 390
    assert page.evaluate(inside, ".bk .acts button")
    assert page.evaluate("document.querySelector('.bk .t').getBoundingClientRect().width") > 300  # the title is not squeezed
    assert errors == []


def test_unassigned_projects_are_a_note_and_assign_shows_what_it_takes(page_on_sandbox):
    page, errors = page_on_sandbox
    open_tab(page, "projects")
    page.wait_for_selector(".ptable")
    counts = page.evaluate("""() => ({ badge: +document.querySelector('#cnt-projects').textContent || 0,
        problems: S.projects.filter(isProblem).length,
        unassigned: S.projects.filter(r => r.issues.some(i => i.kind === 'unclassified')).length })""")
    assert counts["badge"] == counts["problems"]  # the tab counts only what needs fixing
    page.evaluate("() => { doRule(S.projects.find(r => r.path)); }")  # not awaited: it waits for the dialog
    page.wait_for_selector("#rmatch")
    page.fill(".modal input.text", "/")
    assert "Matches " in page.inner_text("#rmatch")
    page.fill(".modal input.text", "no-such-folder-anywhere")
    assert "Matches no project yet" in page.inner_text("#rmatch")
    page.select_option("#rk", "exact")
    assert "Matches 1 project" in page.inner_text("#rmatch")  # the folder itself
    cancel(page)
    assert errors == []


def test_compare_copies_a_hook_and_a_command(page_on_sandbox, tmp_path):
    page, errors = page_on_sandbox
    root = tmp_path / "sandbox"
    path = root / ".claude" / "settings.json"
    path.write_text(json.dumps(dict(json.loads(path.read_text()), hooks={
        "Notification": [{"hooks": [{"type": "command", "command": "say compare-me"}]}]})))
    (root / ".claude" / "commands").mkdir(exist_ok=True)
    (root / ".claude" / "commands" / "only-here.md").write_text("Hello.\n")
    open_tab(page, "compare")
    page.select_option("#cmp-b", label="Work")
    page.click('tr:has-text("say compare-me") [data-cmp="hook"]')
    page.wait_for_function("() => document.querySelector('.cmp') && !document.querySelector('#main').textContent.includes('say compare-me')")
    page.click('[data-cmp="command"][data-name="only-here"]')
    page.wait_for_function("() => document.querySelector('.cmp') && !document.querySelector('[data-name=\"only-here\"]')")
    assert "say compare-me" in (root / ".claude-work" / "settings.json").read_text()
    assert (root / ".claude-work" / "commands" / "only-here.md").read_text() == "Hello.\n"
    assert errors == []


def test_compare_lists_only_the_settings_that_differ(page_on_sandbox):
    page, errors = page_on_sandbox
    open_tab(page, "compare")
    page.select_option("#cmp-b", label="Work")
    page.wait_for_selector("#cmp-all")
    rows = lambda: page.evaluate("document.querySelectorAll('.cmp')[0].querySelectorAll('tbody tr').length")
    some = rows()
    assert page.evaluate("[...document.querySelectorAll('.cmp')[0].querySelectorAll('tbody tr')].every(r => r.classList.contains('diff'))")
    page.click("#cmp-all")
    assert rows() > some and page.get_attribute("#cmp-all", "aria-pressed") == "true"
    page.click("#cmp-all")
    assert rows() == some
    assert errors == []


def test_restore_says_what_it_undoes(page_on_sandbox):
    page, errors = page_on_sandbox
    page.evaluate("async () => { await api('/api/settings/fields', {profile: 'default', values: {language: 'Italiano'}}); }")
    open_tab(page, "backups")
    page.click("[data-restore] >> nth=0")
    page.wait_for_selector(".modal ul.steps li")
    assert "step" in page.inner_text(".modal")
    assert "primary" not in page.get_attribute("[data-restore] >> nth=0", "class")  # Show changes is the routine action
    cancel(page)
    assert errors == []


def cancel(page):
    page.click(".modal [data-close]")
    page.wait_for_selector(".modal", state="detached")


def test_previews_and_apply_to_all_confirmations_render(page_on_sandbox):
    page, errors = page_on_sandbox
    open_tab(page, "profiles")
    page.click('[data-pdel="work"]')
    assert page.is_checked('.modal input[name="pd"][value="merge"]')  # Work has conversations: moving them is the default
    page.select_option("#pd-into", "client")  # picking a profile picks moving
    page.wait_for_function("() => document.querySelector('#pd-plan')?.textContent.includes('Moves to Client')")
    assert page.is_checked('.modal input[name="pd"][value="merge"]')
    page.wait_for_selector("#pd-plan details")
    delete = page.locator('.modal .foot button.danger')
    page.fill("#pd-confirm", "Work")
    assert delete.is_disabled()  # Work has a session open: deleting needs Delete it anyway
    page.check("#pd-force")
    assert delete.is_enabled()
    page.fill("#pd-confirm", "Wor")
    assert delete.is_disabled()
    cancel(page)
    page.click('label.switch:has([data-share="agents"][data-prof="work"])')
    page.wait_for_selector(".modal details")
    cancel(page)
    page.click("#ptemplates")
    page.wait_for_selector("#tp-name")
    cancel(page)
    page.click("[data-newprofile]")
    page.wait_for_selector("#np-label")
    cancel(page)

    open_tab(page, "settings")
    page.click("[data-sall]")
    page.wait_for_selector(".modal ul.plan")
    cancel(page)
    open_tab(page, "backups")
    assert page.query_selector("#bk-auto") is not None
    assert errors == []


def test_profile_by_folder_section(page_on_sandbox):
    page, errors = page_on_sandbox
    open_tab(page, "profiles")
    page.wait_for_selector("#bf-switch", state="attached")
    assert "Rules: folder → profile" in page.inner_text("#main")
    page.fill("#bf-path", "~/code/work/api")
    page.click("#bf-go")
    page.wait_for_function("() => document.querySelector('#bf-result').textContent.includes('~/code/work/api')")
    page.fill("#bf-path", "relative/path")
    page.press("#bf-path", "Enter")
    page.wait_for_function("() => document.querySelector('#bf-result').textContent.includes('absolute')")
    page.click("label.switch:has(#bf-switch)")
    page.wait_for_selector(".modal pre.log")
    assert "cc-profiles shell-init" in page.inner_text(".modal pre.log")
    cancel(page)
    assert not page.is_checked("#bf-switch")  # cancelled: the switch flips back
    page.click("label.switch:has(#bf-switch)")
    page.click('.modal button:has-text("Turn on")')
    page.wait_for_selector(".toast")
    page.wait_for_function("() => document.querySelector('#bf-switch')?.checked")
    assert errors == []



def test_claude_ai_connectors_switches(page_on_sandbox):
    page, errors = page_on_sandbox
    open_tab(page, "mcp")
    page.wait_for_selector('[data-conn="Gmail"]', state="attached")
    assert "claude.ai connectors" in page.inner_text("#main")
    page.click('label.switch:has([data-conn="Gmail"])')
    page.wait_for_selector(".toast")
    page.wait_for_function("() => { const c = document.querySelector('[data-conn=\"Gmail\"]'); return c && !c.checked; }")
    assert "mcp__claude_ai_Gmail in deny of settings.json" in page.inner_text("#main")
    page.click('[data-connforget="Linear"]')
    page.wait_for_function("() => !document.querySelector('[data-conn=\"Linear\"]')")
    page.click("label.switch:has(#conn-all)")
    page.wait_for_function("() => document.querySelector('[data-conn=\"Google Drive\"]')?.disabled")
    assert "All connectors are off" in page.inner_text("#main")
    assert errors == []


def test_browser_for_claude(page_on_sandbox):
    """Skills and MCP servers → Browser for Claude: the local browser added, Chrome at start turned off."""
    page, errors = page_on_sandbox
    open_tab(page, "mcp")
    page.wait_for_selector("#br-add")
    text = page.inner_text("#main")
    assert "Browser for Claude" in text and "npx @playwright/mcp@latest --isolated" in text
    assert "2 claude.ai accounts" in text and "Also on at start in Work (sam@acme.example)" in text
    page.click("#br-add")
    page.click('.modal button:has-text("Add")')
    page.wait_for_selector(".toast")
    # the tab reloads: wait for the section again, now without Add (not for the loading state in between)
    page.wait_for_function("() => document.querySelector('#br-add-all') && !document.querySelector('#br-add')")
    assert "playwright" in page.inner_text("#main .table")  # listed with the MCP servers too
    page.click("#br-chrome-off")
    page.click('.modal button:has-text("Turn off")')
    page.wait_for_function("() => document.querySelector('#br-add-all') && !document.querySelector('#br-chrome-off')")
    text = page.inner_text("#main")
    assert "2 claude.ai accounts" not in text and "Turn it on in Claude Code with /chrome" in text
    page.click("#br-chrome-off-all")  # Work still has it on
    page.wait_for_selector('.modal :text("Changes 1 profile")')
    page.click('.modal button:has-text("Turn off in all")')
    page.wait_for_function("() => document.querySelector('#br-add-all') && !document.querySelector('#br-chrome-off-all')")
    assert errors == []


def test_github_account_per_profile(page_on_sandbox):
    page, errors = page_on_sandbox
    open_tab(page, "profiles")
    # the test server does not set folders up at start: Work gets its own on request
    page.click('[data-ghsetup="work"]')
    page.wait_for_selector('[data-ghacc="work"]')
    assert page.input_value('[data-ghacc="work"]') == "me-at-work"  # ~/.config/gh-work already existed
    # as in Settings: changes are a draft, marked, until Save changes
    page.select_option('[data-ghacc="work"]', "me-personal")
    page.fill('[data-ghname="work"]', "Me At Work")
    page.fill('[data-ghemail="work"]', "me@work.example")
    assert page.is_visible("#gh-bar") and page.inner_text("#gh-count") == "1 profile changed"
    assert "changed" in page.get_attribute('[data-ghrow="work"]', "class")
    page.click("#gh-cancel")
    assert page.input_value('[data-ghacc="work"]') == "me-at-work" and page.is_hidden("#gh-bar")
    page.select_option('[data-ghacc="work"]', "me-personal")
    page.fill('[data-ghname="work"]', "Me At Work")
    page.fill('[data-ghemail="work"]', "me@work.example")
    page.evaluate("window.scrollTo(0, document.documentElement.scrollHeight)")
    y = page.evaluate("window.scrollY")
    page.click("#gh-save")
    page.wait_for_function("() => [...document.querySelectorAll('.pcard')].some(c => c.textContent.includes('GitHub as me-personal'))")
    page.wait_for_function("() => document.querySelector('#gh-bar')?.hidden")
    page.wait_for_function("() => document.querySelector('[data-ghname=\"work\"]')?.value === 'Me At Work'")
    assert y - 150 < page.evaluate("window.scrollY") <= y  # in place (the save bar is gone), not back to the top
    # who the commits go out as, in plain sight, and a warning when it is not the account's address
    now = page.inner_text('[data-ghsub="work"] .ghnow')
    assert "Commits go out as Me At Work <me@work.example>" in now and "not me-personal" in now
    page.click('[data-ghuse="work"]')
    assert page.input_value('[data-ghemail="work"]') == "me-personal@users.noreply.github.com" and page.is_visible("#gh-bar")
    page.click("#gh-save")
    page.wait_for_function("() => document.querySelector('[data-ghsub=\"work\"] .ghnow:not(.warn)')?.textContent.includes('✓ me-personal')")
    # another account: the sign-in command for the profile's own folder
    page.select_option('[data-ghacc="work"]', "+")
    page.wait_for_selector("#gh-cmd")
    assert page.inner_text("#gh-cmd") == "GH_CONFIG_DIR=~/.config/gh-work gh auth login"
    page.keyboard.press("Escape")
    # the accounts: add one in the accounts folder, remove one no profile uses
    page.click("#gh-addacc")
    assert page.inner_text("#gh-cmd") == "GH_CONFIG_DIR=~/.config/gh-accounts gh auth login"
    page.keyboard.press("Escape")
    page.wait_for_selector('[data-ghremove="me-at-work"]')
    page.click('[data-ghremove="me-at-work"]')
    page.click('.modal button:has-text("Remove")')
    page.wait_for_function("() => !document.querySelector('[data-ghremove=\"me-at-work\"]')")
    # a new profile gets its own folder
    page.click("[data-newprofile] >> nth=0")
    page.fill("#np-label", "Noa")
    assert page.inner_text("#np-ghdir") == "~/.config/gh-noa"
    page.click('.modal button:has-text("Create profile")')
    page.wait_for_function("() => [...document.querySelectorAll('.toast')].some(t => t.textContent.includes('~/.config/gh-noa'))")
    assert errors == []


def test_agents_tab(page_on_sandbox):
    page, errors = page_on_sandbox
    open_tab(page, "agents")
    page.click('[data-agent="code-reviewer"]')
    page.wait_for_selector("#ag-name")
    assert page.input_value("#ag-model") == "sonnet" and page.input_value("#ag-tools") == "Read, Grep, Glob, Bash"
    # Cancel puts back what was saved
    assert page.is_disabled("#agundo")
    page.fill("#ag-prompt", "Something else")
    page.select_option("#ag-model", "")
    page.click("#agundo")
    assert page.input_value("#ag-model") == "sonnet" and page.input_value("#ag-prompt") != "Something else"
    assert page.is_disabled("#agundo")
    page.fill("#ag-maxTurns", "15")
    page.click("#agsave")
    page.wait_for_selector(".toast")
    # the form is drawn again from the saved file (Cancel disabled again): until then, New agent… would be
    # replaced by the old form, and the typed 15 alone does not prove the redraw
    page.wait_for_selector("#agundo:disabled")
    page.wait_for_function("() => document.querySelector('#ag-maxTurns')?.value === '15'")
    # a new agent
    page.click("#agnew")
    page.fill("#ag-name", "test-writer")
    page.fill("#ag-description", "Writes tests for new code")
    page.fill("#ag-prompt", "You write tests.")
    page.click("#agsave")
    page.wait_for_selector('[data-agent="test-writer"]')
    assert page.input_value("#ag-name") == "test-writer"
    # the whole file
    page.click("#agraw")
    assert "name: test-writer" in page.input_value("#agrawtext")
    page.keyboard.press("Escape")
    assert errors == []


def test_commands_tab(page_on_sandbox):
    page, errors = page_on_sandbox
    open_tab(page, "commands")
    assert "Free up context" in page.inner_text("tr:has(code:text-is('/compact'))")  # Claude Code's own, read-only
    assert "Claude Code" in page.inner_text("tr:has(code:text-is('/simplify'))")  # a skill that comes with Claude Code
    page.click("#cmd-skills")
    page.wait_for_selector("#tabs button[data-tab='skills'].on", state="attached")
    open_tab(page, "commands")
    page.fill("#extq", "rewind")
    page.wait_for_function("() => document.querySelectorAll('tr:has(td.cmdname)').length === 1")
    page.fill("#extq", "")
    page.click("#scnew")
    page.fill("#sc-name", "/git:commit")  # typed as in Claude Code: the folder and the file
    page.fill("#sc-body", "---\ndescription: Commit the staged changes\n---\nCommit them.\n")
    page.click("#scsave")
    page.wait_for_selector('[data-cmd="git/commit"].on')
    assert "/git:commit" in page.inner_text('[data-cmd="git/commit"]')
    assert "Commit the staged changes" in page.inner_text('[data-cmd="git/commit"]')
    assert "run as /git:commit" in page.inner_text(".editor")
    page.click("#scdel")
    page.click(".modal .btn.danger")
    page.wait_for_selector('[data-cmd="git/commit"]', state="detached")
    assert errors == []


def test_switching_between_extension_tabs(page_on_sandbox):
    """Each tab waits for its own data: coming from MCP, whose data is loaded, used to draw
    the next tab with MCP's data and stop there."""
    page, errors = page_on_sandbox
    for tab, ready in (("mcp", "#mcpnew, .ext-head"), ("commands", "#scnew"), ("mcp", ".ext-head"), ("agents", "#agnew"),
                       ("mcp", ".ext-head"), ("skills", "#sknew"), ("commands", "#scnew")):
        open_tab(page, tab)
        page.wait_for_selector(ready)
    assert errors == []


def test_hooks_and_keyboard_shortcuts_in_settings(page_on_sandbox):
    page, errors = page_on_sandbox
    open_tab(page, "settings")
    page.wait_for_selector("#hk-add")
    page.click("#hk-add")
    page.wait_for_selector("#hk-command")
    assert page.input_value("#hk-event") == "PostToolUse"
    assert "Edit|Write" in page.inner_html("#hk-matchers")  # suggestions for the event
    page.select_option("#hk-event", "SessionStart")
    assert "startup" in page.inner_html("#hk-matchers")
    page.click(".modal .btn.primary")  # no command: refused, and the dialog comes back as it was
    page.wait_for_selector(".toast.err")
    page.wait_for_selector("#hk-command")
    assert page.input_value("#hk-event") == "SessionStart"
    page.fill("#hk-command", "echo started")
    page.fill("#hk-timeout", "5")
    page.click(".modal .btn.primary")
    page.wait_for_selector("[data-hkedit]")
    assert "echo started" in page.inner_text("#hk-sec") and "5 s" in page.inner_text("#hk-sec")
    page.click("[data-hkedit]")
    page.fill("#hk-command", "echo hello")
    page.click(".modal .btn.primary")
    page.wait_for_function("() => document.querySelector('#hk-sec').textContent.includes('echo hello')")
    page.click("[data-hkdel]")
    page.click(".modal .btn.danger")
    page.wait_for_selector("[data-hkedit]", state="detached")

    assert "does not exist yet" in page.inner_text("#kb-sec")
    page.fill("#kb-text", "[]")
    page.dispatch_event("#kb-text", "input")
    assert "bindings" in page.inner_text("#kb-status")
    page.fill("#kb-text", '{"bindings": [{"context": "Chat", "bindings": {"ctrl+e": "chat:externalEditor"}}]}')
    page.click("#kb-save")
    page.wait_for_selector("#kb-del")
    assert "chat:externalEditor" in page.inner_text("#kb-sec table")
    assert [e for e in errors if "400" not in e] == [] and len(errors) == 1  # the hook refused on purpose


def test_disk_space_in_health(page_on_sandbox):
    page, errors = page_on_sandbox
    open_tab(page, "health")
    page.wait_for_selector("#disk-free")
    assert page.locator("#disk-sec tbody tr").count() == 8
    assert page.input_value("#disk-days") == "30"
    page.fill("#disk-days", "100000")
    page.dispatch_event("#disk-days", "change")
    page.wait_for_function("() => document.querySelector('#disk-free')?.disabled")
    assert page.inner_text("#disk-free") == "Nothing to free"
    page.click('[data-diskprof="work"]')
    page.wait_for_selector('[data-diskprof="work"].on')
    assert errors == []


def test_a_limit_at_90_percent_is_told_once(page_on_sandbox):
    """From any tab: a toast when a plan limit reaches 90 %, once per limit and reset."""
    page, errors = page_on_sandbox
    answer = {"state": "ok", "plan": "max", "checked": 1, "limits": [
        {"label": "5 h", "percent": 40, "resets_at": None}, {"label": "Week", "percent": 93, "resets_at": "2099-01-05T10:00:00Z"}]}
    page.route("**/api/quota?*", lambda route: route.fulfill(content_type="application/json", body=json.dumps(answer)))
    page.evaluate("watchQuotas()")
    page.wait_for_function("() => [...document.querySelectorAll('.toast')].some(t => t.textContent.includes('93% of the week limit used'))")
    assert "Sam Example" in page.inner_text(".toast")
    page.evaluate("document.querySelectorAll('.toast').forEach(t => t.remove())")
    page.evaluate("watchQuotas()")
    page.wait_for_timeout(500)
    assert not page.query_selector(".toast")  # told already
    assert errors == []


def test_undo_in_the_result_of_an_operation(page_on_sandbox):
    """The toast after a write offers Undo: it restores that operation's backup and draws the tab again."""
    page, errors = page_on_sandbox
    open_tab(page, "memories")
    page.click(".plist button")
    page.click("[data-mfile]")
    page.wait_for_selector("#mtext")
    ctx = page.evaluate("({profile: S.mem.profile, project: S.mem.project, file: S.mem.file})")
    read = f"api(`/api/memory/file?profile=${{'{ctx['profile']}'}}&project=${{encodeURIComponent({json.dumps(ctx['project'])})}}&file=${{'{ctx['file']}'}}`).then(r => r.content)"
    saved = page.evaluate(read)
    page.fill("#mtext", saved + "\nA line to undo.")
    page.click("#msave")
    page.wait_for_selector(".toast.act button:has-text('Undo')")
    assert "A line to undo." in page.evaluate(read)
    assert page.get_attribute(".toast.act button:has-text('Undo')", "aria-keyshortcuts") == "U"
    page.evaluate("document.activeElement.blur()")  # out of the editor: U is a shortcut, not a letter
    page.keyboard.press("u")
    page.wait_for_function("() => [...document.querySelectorAll('.toast')].some(t => t.textContent.includes('Restored'))")
    assert page.evaluate(read) == saved
    page.wait_for_function("s => document.querySelector('#mtext')?.value === s", arg=saved)  # the editor shows the file again
    assert errors == []


def test_undo_is_only_for_the_last_operation(page_on_sandbox):
    """Undo says what it undoes; a newer operation takes the older Undo away (even with the pointer
    on it), and undoing an operation that is no longer the last asks first, like Backups → Restore."""
    page, errors = page_on_sandbox
    open_tab(page, "memories")
    page.click(".plist button")
    page.click("[data-mfile]")
    page.wait_for_selector("#mtext")
    page.fill("#mtext", page.input_value("#mtext") + "\nFirst.")
    page.click("#msave")
    page.wait_for_selector(".toast[data-undo] .tact")
    assert page.inner_text(".toast[data-undo] .tact") == "Undo"
    first = page.get_attribute(".toast[data-undo] .tact", "aria-label")  # names what it undoes
    assert first.startswith("Undo Edit memory ")
    first_backup = page.get_attribute(".toast[data-undo] .tmsg", "title")
    assert first_backup.startswith("Backup: ~/.cc-profiles/backups/")
    page.hover(".toast[data-undo]")  # kept on screen by the pointer
    page.fill("#mtext", page.input_value("#mtext") + "\nSecond.")
    page.click("#msave")
    page.wait_for_function("b => [...document.querySelectorAll('.toast[data-undo] .tmsg')].some(x => x.title !== b)", arg=first_backup)
    assert page.locator(".toast[data-undo]").count() == 1  # only the last one: the first is gone
    # another operation done elsewhere (another tab): Undo asks before undoing an older one
    page.evaluate("api('/api/memory/save', {profile: S.mem.profile, project: S.mem.project, file: S.mem.file, content: document.querySelector('#mtext').value + '\\nThird.'})")
    page.click(".toast[data-undo] .tact")
    page.wait_for_selector(".modal")
    assert "not the last operation" in page.inner_text(".modal") and "1 newer operation has not been undone yet" in page.inner_text(".modal")
    page.keyboard.press("Escape")
    # a click elsewhere leaves it; its close button takes it away
    page.fill("#mtext", page.input_value("#mtext") + "\nFourth.")
    page.click("#msave")
    page.wait_for_selector(".toast[data-undo]")
    page.hover(".toast[data-undo]")
    page.click("header .sub")
    assert page.locator(".toast[data-undo]").count() == 1
    page.click(".toast[data-undo] .tclose")
    assert page.locator(".toast[data-undo]").count() == 0
    # every toast closes with its close button
    page.evaluate("toast('Something to close')")
    page.click(".toast .tclose")
    assert page.locator(".toast").count() == 0
    assert errors == []


def test_dialogs_keep_and_give_back_the_focus(page_on_sandbox):
    """Tab stays inside a dialog; Esc gives the focus back to the button that opened it."""
    page, errors = page_on_sandbox
    open_tab(page, "profiles")
    page.focus("#ptemplates")
    page.keyboard.press("Enter")
    page.wait_for_selector(".modal")
    for _ in range(12):
        page.keyboard.press("Tab")
        assert page.evaluate("!!document.activeElement.closest('.modal')")
    page.keyboard.press("Shift+Tab")
    assert page.evaluate("!!document.activeElement.closest('.modal')")
    page.keyboard.press("Escape")
    page.wait_for_function("() => document.activeElement?.id === 'ptemplates'")
    page.click("#about-btn")
    page.wait_for_selector("#ab-close")
    for _ in range(40):
        page.keyboard.press("Tab")
    assert page.evaluate("!!document.activeElement.closest('.drawer')")
    page.keyboard.press("Escape")
    assert errors == []


def test_cancel_puts_back_the_saved_text(page_on_sandbox):
    """Skills and Memories editors: Cancel is enabled by a change and undoes it; Save disables it."""
    page, errors = page_on_sandbox
    open_tab(page, "skills")
    page.click("[data-skill]")
    page.wait_for_selector("#sktext")
    saved = page.input_value("#sktext")
    assert page.is_disabled("#skcancel")
    page.fill("#sktext", "changed")
    page.click("#skcancel")
    assert page.input_value("#sktext") == saved and page.is_disabled("#skcancel")
    page.fill("#sktext", saved + "\nOne more line.")
    page.click("#sksave")
    page.wait_for_selector(".toast")
    assert page.is_disabled("#skcancel")
    page.fill("#sktext", "changed")
    page.click("#skcancel")
    assert page.input_value("#sktext") == saved + "\nOne more line."
    open_tab(page, "memories")
    page.click(".plist button")
    page.click("[data-mfile]")
    page.wait_for_selector("#mtext")
    saved = page.input_value("#mtext")
    page.fill("#mtext", "changed")
    page.click("#mcancel")
    assert page.input_value("#mtext") == saved and page.is_disabled("#mcancel")
    assert errors == []


def test_choose_a_folder_in_relink(page_on_sandbox):
    page, errors = page_on_sandbox
    open_tab(page, "projects")
    page.click('button[data-act="relink"]')
    page.wait_for_selector("#relink-path")
    page.fill("#relink-path", "~/code")
    page.click('[data-choose="relink-path"]')  # no dialog in the tests: the browser opens under the field
    page.wait_for_selector("#relink-path-browse .fbitem")
    page.click('#relink-path-browse .fbitem:has-text("work")')
    page.wait_for_selector('#relink-path-browse [data-fbuse$="code/work"]')
    page.click("#relink-path-browse [data-fbuse]")
    assert page.input_value("#relink-path").endswith("code/work") and page.is_hidden("#relink-path-browse")
    page.keyboard.press("Escape")
    assert errors == []


def test_open_a_project_in_a_terminal(page_on_sandbox):
    page, errors = page_on_sandbox
    page.evaluate("api('/api/terminal', {terminal: 'iTerm'}).then(() => api('/api/terminal')).then(t => S.term = t)")
    page.wait_for_function("() => S.term.terminal === 'iTerm'")
    open_tab(page, "projects")
    page.click('button[data-filter="all"]')
    page.click('tr:has-text("code/personal/blog") button[data-act="term"]')
    page.wait_for_function("() => [...document.querySelectorAll('.toast')].some(t => t.textContent.includes('in iTerm'))")
    assert errors == []


def test_the_mac_app_reopens_the_last_tab(page_on_sandbox):
    page, errors = page_on_sandbox
    app = page.context.browser.new_page(user_agent=page.evaluate("navigator.userAgent") + " cc-profiles-app",
                                        viewport={"width": 1440, "height": 900})
    app.goto(page.url)
    app.wait_for_selector(".pcard")
    app.click('#tabs button[data-tab="usage"]')
    app.reload()
    app.wait_for_selector('#tabs button[data-tab="usage"].on')
    reload(page, errors)  # a browser tab starts from Projects
    page.wait_for_selector('#tabs button[data-tab="projects"].on')
    assert errors == []


def test_a_dropped_zip_opens_import(page_on_sandbox):
    page, errors = page_on_sandbox
    page.evaluate("""() => {
      const dt = new DataTransfer();
      dt.items.add(new File(["zip"], "cc-profiles-side-2026-10-28.zip", { type: "application/zip" }));
      document.querySelector("#main").dispatchEvent(new DragEvent("drop", { dataTransfer: dt, bubbles: true }));
    }""")
    page.wait_for_selector("#im-file")
    assert page.input_value("#im-id") == "side" and page.input_value("#im-label") == "Side"
    page.keyboard.press("Escape")
    assert errors == []


def test_a_renamed_folder_shows_when_the_page_comes_back(page_on_sandbox, tmp_path):
    page, errors = page_on_sandbox
    code = tmp_path / "sandbox" / "code" / "personal"
    open_tab(page, "projects")
    page.click('button[data-filter="all"]')
    row = 'tr:has-text("code/personal/blog")'
    assert page.locator(f'{row} button[data-act="relink"]').count() == 0
    os.rename(code / "blog", code / "journal")  # in Finder, say
    page.evaluate("syncedAt = 0; window.dispatchEvent(new Event('focus'))")
    page.wait_for_selector(f'{row} button[data-act="relink"]')  # no reload: the project now needs a relink
    page.click('button[data-tab="health"]')
    page.wait_for_selector('.orphan:has-text("code/personal/blog")')
    os.rename(code / "journal", code / "blog")
    page.evaluate("syncedAt = 0; window.dispatchEvent(new Event('focus'))")
    page.wait_for_selector('.orphan:has-text("code/personal/blog")', state="detached")
    assert errors == []


def test_a_mod_is_shown_copied_and_compared(page_on_sandbox):
    page, errors = page_on_sandbox
    open_tab(page, "plugins")
    row = '#mods .plug-row:has-text("tool-glance")'  # in its own section, not among the plugins
    page.wait_for_selector(row)
    assert page.locator('.plug-row:has-text("tool-glance")').count() == 1
    assert "Adds: Pane, Status line, /tool-calls" in page.inner_text(row)
    assert page.locator('#mods .plug-row:has-text("commit-helper")').count() == 0  # command hooks: not a mod
    open_tab(page, "compare")
    page.select_option("#cmp-b", label="Work")
    page.wait_for_selector('[data-cmp="plugin"][data-name="tool-glance@team"]')
    page.click('[data-cmp="plugin"][data-name="tool-glance@team"]')  # Copy to Work
    page.wait_for_selector("text=The same mods, on or off in both. ✓")
    open_tab(page, "plugins")
    page.click('[data-plugprof="work"]')
    page.wait_for_selector(row)
    page.click('[data-plugprof="default"]')
    page.wait_for_selector('.plug-row:has-text("commit-helper") [data-plugcopy]')
    page.click('.plug-row:has-text("commit-helper") [data-plugcopy]')
    page.select_option("#pp", label="Client")
    page.click('.modal button:has-text("Copy")')
    page.wait_for_selector("text=commit-helper@team copied to Client")
    assert errors == []


def test_merge_into_another_project(page_on_sandbox):
    page, errors = page_on_sandbox
    open_tab(page, "projects")
    page.click('button[data-act="merge"]')
    page.wait_for_selector(".mgitem")
    page.fill("#mg-q", "work/api")
    assert page.locator(".mgitem:visible").count() == 1
    page.check('.mgitem:visible input')
    page.click('.modal button:has-text("Continue")')
    page.wait_for_selector('.modal button:has-text("Merge")')
    assert "~/code/work/api" in page.inner_text(".modal")
    page.click('.modal button:has-text("Merge")')
    page.wait_for_selector(".toast")
    assert "Merged into" in page.inner_text(".toast")
    assert errors == []

def test_status_line_section(page_on_sandbox):
    page, errors = page_on_sandbox
    open_tab(page, "settings")
    assert page.is_disabled("#sl-save")  # nothing to save yet
    page.click('[data-slmode="builtin"]')
    page.wait_for_function("() => document.querySelector('#sl-preview')?.textContent.length > 3")
    page.click('[data-slmove="profile"][data-dir="1"]')  # profile after model
    page.click('[data-slsep="bar"]')
    page.click('[data-slbrall="square"]')
    page.select_option('[data-slbr="profile"]', "curly")
    page.wait_for_function("() => /\\[Opus\\].*\\|.*\\{Default\\}/.test(document.querySelector('#sl-preview').textContent)")
    assert page.is_enabled("#sl-save") and page.inner_text("#sl-dirty") == "Unsaved changes"
    page.click('[data-slpart="time"]')  # ticked: it joins the end of the line
    order = page.eval_on_selector_all("[data-slitem]", "ls => ls.map(l => l.dataset.slitem)")
    assert order.index("time") == 5
    page.click('[data-slpart="limit"]')
    page.click('[data-slpart="tokens"]')
    page.wait_for_function("() => /5h:78%.*question:12k session:340k/.test(document.querySelector('#sl-preview').textContent)")
    page.click('[data-sllim="left"]')  # the quota left, with the time to the reset
    assert page.get_attribute('[data-sllim="left"]', "aria-pressed") == "true"
    page.wait_for_function("() => /5h:22%→1h20m/.test(document.querySelector('#sl-preview').textContent)")
    assert "limits=left" in page.text_content("#sl-script")
    assert page.inner_text('[data-slitem="limit"] .smp') == "[5h:22%→1h20m]"  # square brackets for all, above
    page.click('[data-sllim="used"]')
    page.wait_for_function("() => /5h:78%/.test(document.querySelector('#sl-preview').textContent)")
    page.click('[data-slmode="custom"]')
    page.wait_for_selector("#sl-cmd")
    page.click('[data-slmode="off"]')
    assert page.query_selector("#sl-cmd") is None and page.query_selector("#sl-preview") is None
    assert errors == []


def test_status_line_presets_fill_the_draft(page_on_sandbox):
    page, errors = page_on_sandbox
    open_tab(page, "settings")
    page.click('[data-slmode="builtin"]')
    pressed = lambda: page.eval_on_selector_all("[data-slpreset][aria-pressed=true]", "bs => bs.map(b => b.dataset.slpreset)")
    assert pressed() == ["developer"]  # the editor starts from the same pieces
    page.click("#sl-save")
    page.wait_for_function("() => document.querySelector('#sl-save')?.disabled")
    page.click('[data-slpreset="usage"]')
    assert pressed() == ["usage"] and page.is_enabled("#sl-save")  # filled, not saved
    assert page.get_attribute('[data-slpreset="usage"]', "title").startswith("Model, tokens")
    page.wait_for_function("() => /^Opus \\| question:12k session:340k \\| \\$1\\.27 \\| 5h:22%→1h20m \\| 7d:59%$/"
                           ".test(document.querySelector('#sl-preview').textContent)")
    order = page.eval_on_selector_all("[data-slitem] input:checked", "cs => cs.map(c => c.dataset.slpart)")
    assert order == ["model", "tokens", "cost", "limit", "week"]
    assert page.get_attribute('[data-sllim="left"]', "aria-pressed") == "true"
    page.click("#sl-colors")  # any change of its own: no preset matches any more
    assert pressed() == []
    page.click('[data-slpreset="essential"]')
    page.wait_for_function("() => document.querySelector('#sl-preview').textContent === 'Default · Opus · ctx:42%'")
    page.click('[data-slpreset="developer"]')  # back to what is saved
    assert page.is_disabled("#sl-save") and pressed() == ["developer"]
    assert errors == []


def test_general_settings_wait_for_save(page_on_sandbox):
    page, errors = page_on_sandbox
    open_tab(page, "settings")
    assert page.is_hidden("#gen-bar")
    page.select_option('[data-sfield="timeFormat"]', "12-hour")
    page.wait_for_selector("#gen-bar:not([hidden])")
    assert page.inner_text("#gen-count") == "1 unsaved change"
    assert page.get_attribute('[data-srow="timeFormat"]', "class") == "srow changed"
    page.select_option('[data-sfield="timeFormat"]', "24-hour")  # back to the saved value: no change left
    page.wait_for_selector("#gen-bar[hidden]", state="attached")
    page.select_option('[data-sfield="editorMode"]', "vim")
    page.click("#gen-cancel")
    assert page.input_value('[data-sfield="editorMode"]') == ""
    page.select_option('[data-sfield="editorMode"]', "vim")
    y = page.evaluate("window.scrollY")
    page.click("#gen-save")
    page.wait_for_selector(".toast")
    page.wait_for_selector("#gen-bar[hidden]", state="attached")
    assert page.input_value('[data-sfield="editorMode"]') == "vim"
    assert abs(page.evaluate("window.scrollY") - y) < 5  # the page stays where it was
    assert errors == []



@pytest.mark.parametrize("theme", ["light", "dark"])
def test_backup_changes_view(page_on_sandbox, theme):
    page, errors = page_on_sandbox
    page.evaluate(f"setTheme('{theme}')")
    page.evaluate("api('/api/settings/field', { profile: 'default', key: 'timeFormat', value: '12-hour' })")
    open_tab(page, "backups")
    page.click("[data-bchanges]")
    page.wait_for_selector(".drawer.wide pre.diff span.a")
    text = page.inner_text(".drawer")
    assert "Files copied before a change" in text and "settings.json" in text and "12-hour" in text
    assert page.get_attribute(".drawer", "role") == "dialog"
    page.wait_for_function("() => document.querySelector('.drawer').getAnimations().every(a => a.playState === 'finished')")
    pytest.importorskip("axe_playwright_python")
    assert axe_violations(page) == []
    page.keyboard.press("Escape")
    assert page.query_selector(".drawer") is None
    assert page.evaluate("document.activeElement.dataset.bchanges")  # focus back on the button
    assert errors == []


def test_usage_export_and_sessions(page_on_sandbox):
    page, errors = page_on_sandbox
    open_tab(page, "usage")
    page.wait_for_selector(".usess [data-usess]")
    assert page.inner_text(".usess thead th") == "Conversation"
    assert page.eval_on_selector_all(".usess tbody tr", "rs => rs.length") <= 10
    with page.expect_download() as dl:
        page.click("#u-csv")
    assert dl.value.suggested_filename == "cc-profiles-usage-all-30d.csv"
    title = page.inner_text(".usess [data-usess]")
    page.click(".usess [data-usess]")
    page.wait_for_selector('#tabs button[data-tab="conversations"][aria-current="page"]')
    page.wait_for_selector(".ccard.on")
    page.wait_for_selector(".convview")
    assert title in page.inner_text(".ccard.on") or title == "No prompt"
    assert errors == []


def test_keep_a_backup(page_on_sandbox):
    page, errors = page_on_sandbox
    page.evaluate("async () => { await api('/api/settings/fields', {profile: 'default', values: {language: 'Italiano'}}); }")
    open_tab(page, "backups")
    assert "never" not in page.inner_text("#bk-auto") and page.input_value("#bk-auto") == "90"
    page.click("[data-bkeep]")
    page.wait_for_selector('[data-bkeep][aria-pressed="true"]')
    assert page.is_disabled("[data-bdel]") and "kept" in page.inner_text(".bk .t")
    page.click("[data-bkeep]")
    page.wait_for_selector('[data-bkeep][aria-pressed="false"]')
    assert page.is_enabled("[data-bdel]")
    assert errors == []



def test_a_new_version_is_written_in_orange(page_on_sandbox):
    """About panel: Check for updates writes the new version in the accent orange."""
    page, errors = page_on_sandbox
    page.click("#about-btn")
    page.wait_for_selector("#upd-check", timeout=15000)
    page.route("**/api/update", lambda route: route.fulfill(content_type="application/json", body=json.dumps(
        {"current": "0.6.5", "latest": "0.6.6", "newer": True, "can_update": True, "command": "pipx upgrade cc-profiles"})))
    page.click("#upd-check")
    page.wait_for_selector("#upd-status .newver")
    assert page.inner_text("#upd-status .newver") == "0.6.6"
    color, accent = page.evaluate("""() => [getComputedStyle(document.querySelector('#upd-status .newver')).color,
        (() => { const s = document.createElement('span'); s.style.color = 'var(--accent)'; document.body.append(s);
                 const c = getComputedStyle(s).color; s.remove(); return c; })()]""")
    assert color == accent
    assert errors == []


def test_the_page_waits_for_a_restart_after_a_python_update(page_on_sandbox):
    """The server answers that Python was updated under it and that it is starting again:
    the page shows the restart dialog instead of only the error, then reloads."""
    page, errors = page_on_sandbox
    page.click("#about-btn")
    page.wait_for_selector("#upd-check", timeout=15000)
    page.route("**/api/update", lambda route: route.fulfill(status=500, content_type="application/json", body=json.dumps(
        {"error": "Python was updated after cc-profiles started", "restarting": True})))
    page.evaluate("window.notReloaded = true")
    page.click("#upd-check")
    page.wait_for_selector('.modal[aria-label="Restarting"]')
    assert "Python was updated" in page.inner_text('.modal[aria-label="Restarting"]')
    page.wait_for_function("() => !window.notReloaded")  # the server answers: the page reloads
    page.wait_for_selector(".pcard")
    # on purpose: the answer above, and the check that the server is back, cut short by the reload
    errors[:] = [e for e in errors if "500" not in e and not e.endswith("/ net::ERR_ABORTED")]
    assert errors == []


def test_share_a_projects_memory_with_another_profile(page_on_sandbox):
    """Memories tab: Share with… says what happens, then the project is marked shared and the
    other profile can be stopped again."""
    page, errors = page_on_sandbox
    open_tab(page, "memories")
    page.click('[data-mproj]:has-text("code/personal/blog")')
    page.wait_for_selector("#mshare")
    assert "Only this profile uses these memories" in page.inner_text(".memshare")
    page.click("#mshare")
    page.wait_for_function("() => document.querySelector('#msplan')?.textContent.includes('will read and write these memories')")
    page.select_option("#msp", "client")
    page.click('.modal button:has-text("Share")')
    page.wait_for_function("() => document.querySelector('.memshare')?.textContent.includes('Shared with')")
    assert "Client" in page.inner_text(".memshare")
    assert page.is_visible('[data-mproj]:has-text("code/personal/blog") .badge.b-shared')
    page.click('[data-mshare-off="client"]')
    page.click('.modal button:has-text("Separate")')
    page.wait_for_function("() => document.querySelector('.memshare')?.textContent.includes('Only this profile')")
    assert errors == []


def test_edit_a_sandbox_list_in_settings(page_on_sandbox, tmp_path):
    page, errors = page_on_sandbox
    path = tmp_path / "sandbox" / ".claude" / "settings.json"
    kept = {"path": "~/Reports", "access": "write"}
    path.write_text(json.dumps(dict(json.loads(path.read_text()), sandbox={"filesystem": {"ask": [kept, "~/Notes"]}})))
    open_tab(page, "settings")
    box = '[data-sfield="sandbox.filesystem.ask"]'
    page.wait_for_selector(box)
    assert page.input_value(box) == "~/Notes"
    assert "1 entry with options, kept" in page.inner_text('[data-srow="sandbox.filesystem.ask"]')
    page.fill(box, "~/Notes\n~/Documents\n")
    assert page.is_visible("#gen-bar")
    page.fill(box, "~/Notes")  # undone by hand: nothing to save
    assert not page.is_visible("#gen-bar")
    page.fill(box, "~/Notes\n~/Documents\n")
    page.click("#gen-save")
    page.wait_for_function("() => document.querySelector('#gen-bar')?.hidden")
    assert json.loads(path.read_text())["sandbox"]["filesystem"]["ask"] == ["~/Notes", "~/Documents", kept]
    assert errors == []


def test_toast_has_a_bar_for_the_time_left(page_on_sandbox):
    page, errors = page_on_sandbox
    bar = """() => { const c = getComputedStyle(document.querySelector('.toast'), '::after');
        return [c.animationName, c.animationDuration]; }"""
    page.evaluate("toast('Saved')")
    assert page.evaluate(bar) == ["toast-time", "3.5s"]
    page.hover(".toast .tmsg")
    assert page.evaluate(bar)[0] == "none"  # held: the bar is empty and the toast stays
    page.mouse.move(5, 5)
    assert page.evaluate(bar)[0] == "toast-time"
    page.wait_for_function("() => !document.querySelector('.toast')", timeout=8000)
    page.evaluate("toast('Failed', '', true)")
    assert page.evaluate(bar) == ["toast-time", "6s"]
    page.emulate_media(reduced_motion="reduce")
    assert page.evaluate(bar)[0] == "none"
    assert errors == []


def test_fix_a_memory_index_from_the_page(page_on_sandbox, tmp_path):
    page, errors = page_on_sandbox
    folder = next(p for p in (tmp_path / "sandbox" / ".claude" / "projects").glob("*code-personal-blog"))
    index = folder / "memory" / "MEMORY.md"
    index.write_text(index.read_text() + "- [Gone](gone.md) — deleted\n" + "- filler\n" * 210)
    open_tab(page, "memories")
    page.click('[data-mproj]:has-text("code/personal/blog")')
    page.wait_for_selector("#mfix")
    assert "Claude Code does not load its last" in page.inner_text(".memindex")
    assert page.is_visible('[data-mproj]:has-text("code/personal/blog") .badge.b-warn')
    page.click("#mfix")
    page.click('.modal button:has-text("Fix index")')
    page.wait_for_function("() => !document.querySelector('#mfix')")
    assert "gone.md" not in index.read_text() and "the first 200 lines" in page.inner_text(".memindex")
    assert errors == []


def test_closing_move_memory_while_it_loads_projects(page_on_sandbox):
    """Move memory…: another profile picked and the dialog closed before its projects arrive."""
    page, errors = page_on_sandbox
    open_tab(page, "memories")
    page.click('[data-mproj]:has-text("code/work/api")')
    page.click("[data-mfile]")
    page.click("#mmove")
    page.select_option("#mvp", "work")
    page.keyboard.press("Escape")
    page.wait_for_timeout(500)  # the answer comes after the dialog is gone
    assert errors == []


def test_profiles_show_the_plan_limits(page_on_sandbox):
    page, errors = page_on_sandbox
    open_tab(page, "profiles")
    page.wait_for_selector('[data-quota="default"] .qrow')
    rows = page.eval_on_selector_all('[data-quota="default"] .qrow', "rs => rs.map(r => [r.className, r.innerText])")
    assert [r[1].split()[:2] for r in rows] == [["5", "h"], ["Week", "81%"], ["Week", "·"]]
    # "resets at 9:30 PM" on the same day, "resets Mon 12:04 AM" when the 5 hours end after midnight
    assert "34%" in rows[0][1] and re.search(r"resets (at|[A-Z][a-z]{2}) ", rows[0][1]) and "resets " in rows[1][1]
    assert rows[1][0] == "qrow mid" and rows[0][0] == "qrow"  # orange from 75 %
    assert page.get_attribute('[data-quota="default"] .qbar', "aria-valuenow") == "34"
    assert "Checked at" in page.inner_text('[data-qcheck="default"]')
    with page.expect_request(lambda r: "/api/quota?profile=default&fresh=1" in r.url):  # Refresh asks again
        page.click('[data-qrefresh="default"]')
    page.wait_for_selector('[data-quota="default"] .qrow')
    assert not page.query_selector('[data-quota="work"]')  # signed out: nothing to ask
    cards = page.eval_on_selector_all(".acard", "cs => cs.map(c => c.innerText)")
    assert "Max 5×" in cards[0] and "Member since Mar 2025" in cards[0] and "extra usage off" in cards[0]
    assert "Acme" in cards[1] and "signed out: log in again with /login" in cards[1]
    assert "Not signed in to claude.ai: Client" in page.inner_text("#main")
    assert "log in again" in page.inner_text(".prow:has-text('sam@acme.example')")
    # About → Plan limits: Left shows what remains, coloured by what is used
    page.click("#about-btn")
    page.click('#ab-quota [data-quota-set="left"]')
    assert page.get_attribute('#ab-quota [data-quota-set="left"]', "aria-pressed") == "true"
    page.keyboard.press("Escape")
    rows = page.eval_on_selector_all('[data-quota="default"] .qrow', "rs => rs.map(r => [r.className, r.innerText])")
    assert "66%" in rows[0][1] and re.search(r"left · resets (at|[A-Z][a-z]{2}) ", rows[0][1]) and "19%" in rows[1][1] and rows[1][0] == "qrow mid"
    assert page.get_attribute('[data-quota="default"] .qbar', "aria-label") == "5 h left"
    reload(page, errors)
    page.wait_for_selector(".pcard")
    open_tab(page, "profiles")
    page.wait_for_selector('[data-quota="default"] .qrow')
    assert "66%" in page.inner_text('[data-quota="default"] .qrow')  # remembered
    if importlib.util.find_spec("axe_playwright_python"):
        assert axe_violations(page) == []
    assert errors == []


def test_a_profile_whose_folder_is_gone(page_on_sandbox, tmp_path):
    """Its folder removed outside cc-profiles: every tab still renders, Profiles says what to do."""
    page, errors = page_on_sandbox
    shutil.rmtree(tmp_path / "sandbox" / ".claude-client")
    reload(page, errors)
    page.wait_for_selector(".pcard")
    for tab in page.eval_on_selector_all("#tabs button[data-tab]", "bs => bs.map(b => b.dataset.tab)"):
        page.click(f'#tabs button[data-tab="{tab}"]')
        page.wait_for_function("() => { const m = document.querySelector('#main');"
                               " return m.children.length && !m.querySelector('.spinner'); }", timeout=10000)
    open_tab(page, "profiles")
    row = page.locator(".prow:has-text('folder missing')")
    assert "~/.claude-client does not exist any more" in row.inner_text()
    assert row.locator("[data-pext]").count() == 0 and row.locator("[data-pdel]").count() == 1
    assert errors == []


def test_automatic_export_and_restore_from_it(page_on_sandbox, tmp_path):
    """About → Automatic export: on, Export now; then a profile whose folder is gone comes back from it."""
    page, errors = page_on_sandbox
    page.click("#about-btn")
    page.wait_for_selector("#ab-exp")
    assert page.get_attribute('[data-exp-set=""]', "aria-pressed") == "true"  # off by default
    page.click('[data-exp-set="day"]')
    page.wait_for_selector('[data-exp-set="day"].on')
    page.click("#exp-now")
    page.wait_for_function("() => document.querySelector('#exp-status')?.textContent.includes('Last export')", timeout=30000)
    assert "Next" in page.inner_text("#exp-status")
    page.keyboard.press("Escape")
    shutil.rmtree(tmp_path / "sandbox" / ".claude-client")
    reload(page, errors)
    page.wait_for_selector(".pcard")
    open_tab(page, "profiles")
    page.click("[data-prestore]")
    page.click(".modal button:has-text('Restore')")
    page.wait_for_selector("[data-prestore]", state="detached")
    assert (tmp_path / "sandbox" / ".claude-client").is_dir()
    assert errors == []


def test_smart_routing_tab(page_on_sandbox):
    page, errors = page_on_sandbox
    page.click('#tabs button[data-tab="routing"]')
    page.wait_for_selector("#rt-on", state="attached")
    assert page.is_hidden("#rt-bar") and not page.is_checked("#rt-on")
    # a task to try, with settings that are not saved yet
    page.fill("#rt-task", "Security review of the login")
    page.press("#rt-task", "Enter")
    page.wait_for_selector("#rt-tried b")
    assert "Opus" in page.inner_text("#rt-tried")
    page.click('[data-rtmode="economy"]')
    page.wait_for_selector("#rt-bar:not([hidden])")
    # a new rule goes first; one without a name is refused
    page.click("#rt-add")
    page.fill("#rr-words", "invoice*")
    page.click(".modal .btn.primary")
    page.fill("#rr-name", "Invoices")
    page.select_option("#rr-target", "opus")
    page.click(".modal .btn.primary")
    page.wait_for_selector(".rtrules tbody tr:first-child:has-text('Invoices')")
    page.click("#rt-save")
    page.wait_for_selector(".modal-bg")
    assert "cc-simple" in page.inner_text(".modal")
    page.click(".modal .btn.primary")
    page.wait_for_selector(".rtstatus >> text=on · economy")
    assert page.is_checked("#rt-on") and page.is_hidden("#rt-bar")
    # a profile follows the global settings until it gets its own
    page.click('[data-rtscope="work"]')
    page.click("#rt-own")
    page.wait_for_selector("#rt-inherit")
    page.click('[data-rtmode="off"]')
    page.click("#rt-save")
    page.wait_for_selector(".rtstatus >> text=off")
    assert errors == []


def test_local_model_section(page_on_sandbox):
    page, errors = page_on_sandbox
    page.click('#tabs button[data-tab="routing"]')
    page.wait_for_selector("#rl-edit")
    assert page.is_disabled("#rt-local")  # nothing to turn on until a model is set up
    page.click("#rl-edit")
    page.fill("#rl-url", "https://example.com")
    page.fill("#rl-model", "tiny:1b")
    page.click(".modal .btn.primary")  # refused: the form comes back with what was written
    page.wait_for_selector(".toast:has-text('on this computer')")
    page.wait_for_selector("#rl-url")
    assert page.input_value("#rl-model") == "tiny:1b"
    page.fill("#rl-url", "http://127.0.0.1:9")
    page.click(".modal .btn.primary")
    page.wait_for_selector("#rl-remove")
    assert "not available" in page.inner_text("section:has(#rl-remove)")
    page.click("#rl-check")
    page.wait_for_selector("#rl-result >> text=No answer")
    page.click("label.switch:has(#rt-local)")
    page.wait_for_selector("#rt-bar:not([hidden])")
    page.click("#rt-cancel")
    page.click("#rl-remove")
    page.click(".modal .btn.danger")
    page.wait_for_selector("#rl-remove", state="detached")
    assert [e for e in errors if "400 (Bad Request)" not in e] == []  # the address that was refused
