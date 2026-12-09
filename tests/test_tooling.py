"""Tests for the repository's tooling: the Claude Code hook and skills in .claude/,
and the plugin marketplace."""
import re
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import App, FakeHome, ROOT

GUARD = ROOT / ".claude" / "hooks" / "sandbox_guard.py"


def guard(command, tool="Bash"):
    data = json.dumps({"tool_name": tool, "tool_input": {"command": command}})
    return subprocess.run([sys.executable, str(GUARD)], input=data, capture_output=True, text=True).returncode


@pytest.mark.parametrize("command", [
    "cc-profiles",
    ".venv/bin/cc-profiles --port 4799",
    "python3 -m cc_profiles --no-browser",
    ".venv/bin/python -m cc_profiles open",
    "cd ~/code/cc-profiles && cc-profiles open",
    "cc-profiles install-command",
    "HOME=$HOME cc-profiles",
    "HOME=~ .venv/bin/cc-profiles",
    "HOME=/tmp/sandbox true; cc-profiles",  # HOME=… before a command holds for that command only
    "CC_PROFILES_HOME=/tmp/data cc-profiles open",  # the profiles are still the real ones
    "git status\ncc-profiles open",  # a new line outside quotes separates commands
    "(cc-profiles open)",
    "echo $(cc-profiles open)",
    "cat <<'EOF'\ntext\nEOF\ncc-profiles open",  # once the here-document ends, commands count again
])
def test_guard_blocks_the_app_on_the_real_home(command):
    assert guard(command) == 2


@pytest.mark.parametrize("command", [
    "cc-profiles label",
    "cc-profiles --version",
    ".venv/bin/cc-profiles open --help",
    'HOME="/tmp/sandbox" .venv/bin/cc-profiles --port 4799',
    "export HOME=/tmp/sandbox; cc-profiles open",
    "env -i HOME=/tmp/sandbox PATH=/usr/bin .venv/bin/cc-profiles open",
    ".venv/bin/python -m pytest -q",
    "cd ~/code/cc-profiles && git status",
    "cat ~/.claude/commands/cc-profiles.md",
    "pipx install cc-profiles",
    "git commit -m 'run cc-profiles open'",
    'git commit -m "Fix startup\n\ncc-profiles open gave up waiting."',  # a new line inside quotes
    "echo \"cc-profiles; cc-profiles open\"",
    "git commit -F - <<'EOF'\nFix it\n\ncc-profiles did not write this file\nEOF\ngit push",  # a here-document is text
    "cat > notes.md <<EOF\ncc-profiles open\nEOF",
    "",
])
def test_guard_allows_everything_else(command):
    assert guard(command) == 0


def test_sandbox_home_loads_in_the_app(tmp_path):
    root = tmp_path / "sandbox"
    r = subprocess.run([sys.executable, str(ROOT / ".claude" / "skills" / "sandbox" / "make_home.py"), str(root)],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert Path(r.stdout.strip()) == root
    app = App(FakeHome(root))
    try:
        assert [p["id"] for p in app.get("/api/profiles")] == ["default", "client", "work"]
        assert len(app.get("/api/projects")) >= 5
    finally:
        app.stop()


def test_plugin_marketplace_manifests():
    market = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text())
    (entry,) = market["plugins"]
    plugin_dir = ROOT / entry["source"]
    manifest = json.loads((plugin_dir / ".claude-plugin" / "plugin.json").read_text())
    assert manifest["name"] == entry["name"] == "cc-profiles"
    command = (plugin_dir / "commands" / "open.md").read_text()
    # /cc-profiles:open restart|stop: the arguments reach cc-profiles open, which Claude runs with
    # its Bash tool (the directory takes a ! line or Bash in allowed-tools only from Verified organizations)
    assert "Run `cc-profiles open $ARGUMENTS` with the Bash tool" in command
    assert 'argument-hint: "[restart|stop]"' in command and "allowed-tools" not in command and "!`" not in command
    # no unpinned install step in what the directory reads; privacyPolicyUrl is a listing field it reads
    for text in (manifest["description"], entry["description"], command):
        assert "install cc-profiles" not in text and "| sh" not in text
    assert set(manifest) <= {"name", "displayName", "version", "description", "author", "homepage", "repository",
                             "documentationUrl", "privacyPolicyUrl", "license", "keywords"}
    # without documentationUrl the directory took the README's first link, the logo
    assert manifest["documentationUrl"] == manifest["homepage"]


# The only files of the docs site that are Liquid by design: everything else is rendered as written.
DOCS_LIQUID = {"_layouts/default.html", "_includes/nav-icon.html", "search.json", "llms.txt", "llms-full.txt"}
# What GitHub Pages' Jekyll 3.10 (Liquid 4) offers and search.json may use: no plugin adds filters there.
JEKYLL_FILTERS = {"strip_html", "markdownify", "jsonify", "truncate", "relative_url", "where", "replace",
                  "split", "first", "remove_first", "strip", "append"}


def test_docs_build_on_github_pages():
    """GitHub Pages renders docs/ with Jekyll: Liquid tags in a page break the build,
    and every page in the sidebar must exist."""
    for f in (ROOT / "docs").rglob("*"):
        rel = f.relative_to(ROOT / "docs").as_posix()
        if not f.is_file() or f.suffix not in (".md", ".html", ".json", ".yml", ".css", ".svg") or rel in DOCS_LIQUID:
            continue
        text = f.read_text()
        assert "{{" not in text and "{%" not in text, f"docs/{rel}: Liquid syntax breaks the docs site"
    nav = (ROOT / "docs" / "_data" / "nav.yml").read_text()
    for url in __import__("re").findall(r"url: ([\w/.-]+\.md)", nav):
        assert (ROOT / "docs" / url).is_file(), f"docs/_data/nav.yml links {url}, which does not exist"
    assert (ROOT / "docs" / "CNAME").read_text().strip() == "cc-profiles.andreaia.com"
    # every page is in the sidebar (and so in search, llms.txt and the sitemap's order), except the 404 page
    pages = {p.relative_to(ROOT / "docs").as_posix() for p in (ROOT / "docs").rglob("*.md") if "assets" not in p.parts}
    linked = set(__import__("re").findall(r"url: ([\w/.-]+\.md)", nav))
    assert pages - linked == {"404.md"}, pages - linked


def test_docs_search_index_uses_only_github_pages_filters():
    """search.json is built by GitHub Pages' Jekyll, which we cannot run here: check that it is
    a page without layout and that its Liquid uses only filters Jekyll 3.10 / Liquid 4 have."""
    import re
    text = (ROOT / "docs" / "search.json").read_text()
    assert text.startswith("---\nlayout: null\n---\n"), "search.json needs front matter, or Jekyll copies it as is"
    used = set()
    for out, tag in re.findall(r"\{\{-?(.*?)-?\}\}|\{%-?(.*?)-?%\}", text, re.S):
        body = re.sub(r'"[^"]*"|\'[^\']*\'', '""', out or tag)  # a | inside a string is no filter
        used |= set(re.findall(r"\|\s*(\w+)", body))
    assert "jsonify" in used and "site.data.nav" in text
    assert used <= JEKYLL_FILTERS, f"filters GitHub Pages' Jekyll does not have: {used - JEKYLL_FILTERS}"
    layout = (ROOT / "docs" / "_layouts" / "default.html").read_text()
    assert "'/search.json' | relative_url" in layout, "the search box reads the index through relative_url"
    assert "<script src" not in layout, "the docs site loads no external script"


def test_docs_code_blocks_have_a_copy_button():
    layout = (ROOT / "docs" / "_layouts" / "default.html").read_text()
    css = (ROOT / "docs" / "assets" / "site.css").read_text()
    assert 'querySelectorAll(".doc pre")' in layout and "navigator.clipboard.writeText" in layout
    assert ".doc .copy" in css and 'aria-label", "Copy the code"' in layout  # an icon, always visible
    assert 'id="toc"' in layout and ".toc a.on" in css  # On this page
    assert "/getting-started.html#install" in layout and "## Install" in (ROOT / "docs" / "getting-started.md").read_text()


def test_docs_page_navigation():
    """Previous and next page in sidebar order, a # link on section titles, the date of the last
    commit, and screenshots that follow the theme picked on the site, not only the system one."""
    layout = (ROOT / "docs" / "_layouts" / "default.html").read_text()
    css = (ROOT / "docs" / "assets" / "site.css").read_text()
    assert 'class="pager"' in layout and 'rel="prev"' in layout and 'rel="next"' in layout and ".pager" in css
    assert 'a.className = "anchor"' in layout and ".doc .anchor" in css
    assert 'id="updated"' in layout and "api.github.com/repos/andreaiannarone/cc-profiles/commits" in layout
    assert '.doc picture source' in layout and "prefers-color-scheme" in layout
    readme = (ROOT / "README.md").read_text()
    for pic in re.findall(r"<picture>.*?</picture>", readme, re.S):  # screenshots are dark unless light is picked
        assert "logo" in pic or ('media="not all"' in pic and re.search(r'<img src="[^"]*-dark\.', pic)), pic
    assert 'box.className = "zoom"' in layout and "dialog.zoom" in css  # screenshots open full size
    assert 'class="feedback"' in layout and "issues/new" in layout
    assert 'id="suggest"' in (ROOT / "docs" / "404.md").read_text() and 'getElementById("suggest")' in layout


def test_docs_seo_and_llms_files():
    """Every sidebar page has a meta description under 160 characters; the FAQ page and the
    FAQPage data ask the same questions; robots.txt points to the sitemap and lets AI crawlers in."""
    import re
    nav = (ROOT / "docs" / "_data" / "nav.yml").read_text()
    entries = re.findall(r"\{ title: ([^,]+), url: ([\w/.-]+\.md)(?:, description: \"([^\"]*)\")? \}", nav)
    assert entries and all(d and len(d) <= 160 for _, _, d in entries), [t for t, _, d in entries if not d or len(d) > 160]
    faq_page = (ROOT / "docs" / "faq.md").read_text()
    faq_data = re.findall(r"^- q: (.+)$", (ROOT / "docs" / "_data" / "faq.yml").read_text(), re.M)
    assert faq_data and re.findall(r"^## (.+)$", faq_page, re.M) == faq_data
    robots = (ROOT / "docs" / "robots.txt").read_text()
    assert "Sitemap: https://cc-profiles.andreaia.com/sitemap.xml" in robots and "ClaudeBot" in robots and "GPTBot" in robots
    config = (ROOT / "docs" / "_config.yml").read_text()
    assert "jekyll-sitemap" in config and "url: https://cc-profiles.andreaia.com" in config
    layout = (ROOT / "docs" / "_layouts" / "default.html").read_text()
    for tag in ('rel="canonical"', 'og:description', 'twitter:card', 'application/ld+json', '"FAQPage"', '"SoftwareApplication"'):
        assert tag in layout, tag
    for name in ("llms.txt", "llms-full.txt"):
        text = (ROOT / "docs" / name).read_text()
        assert text.startswith(f"---\nlayout: null\npermalink: /{name}\n"), name



def test_pre_commit_hook_refuses_a_commit_while_a_test_fails(tmp_path):
    """.githooks/pre-commit runs the tests when code is staged, and only then."""
    hook = ROOT / ".githooks" / "pre-commit"
    # inside a real commit git sets GIT_DIR, GIT_INDEX_FILE…: without clearing them, these commands
    # would work on the repository being committed instead of the temporary one
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    git = lambda *a: subprocess.run(["git", *a], cwd=tmp_path, env=env, capture_output=True, text=True, check=True)
    hook_run = lambda: subprocess.run(["sh", str(hook)], cwd=tmp_path, env=env, capture_output=True, text=True)
    git("init", "-q")
    py = tmp_path / ".venv" / "bin" / "python"
    py.parent.mkdir(parents=True)
    py.write_text("#!/bin/sh\necho 'FAILED tests/test_x.py::test_y'\necho '1 failed, 2 passed'\nexit 1\n")
    py.chmod(0o755)
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "a.md").write_text("x")
    git("add", "docs/a.md")
    assert hook_run().returncode == 0  # docs only: no tests
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "b.py").write_text("x = 1\n")
    git("add", "src/b.py")
    r = hook_run()
    assert r.returncode == 1 and "FAILED tests/test_x.py::test_y" in r.stderr and "nothing committed" in r.stderr
    py.write_text("#!/bin/sh\nexit 0\n")
    assert hook_run().returncode == 0


def test_free_ports_are_never_handed_out_twice():
    """A port given to one test must not reach another worker's server: a test that stops
    whatever cc-profiles runs on its port would stop that server (see free_port)."""
    from conftest import PORT_BASE, PORT_ROOM, free_port, port_range
    ports = [free_port() for _ in range(20)]
    assert len(set(ports)) == 20
    start, span = port_range()
    assert all(start <= p < start + span for p in ports)
    assert PORT_BASE <= start and start + span <= PORT_BASE + PORT_ROOM  # never another worker's


def test_logo_files_are_drawn_from_the_mascot():
    """Every logo file comes from src/cc_profiles/mascot.py through scripts/make_logo.py."""
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "make_logo.py"), "--check"], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    sys.path.insert(0, str(ROOT / "src"))
    from cc_profiles import macapp, mascot, web
    assert web.MASCOT == mascot.favicon_grid() and macapp.LOGO == tuple(r.replace("e", "o") for r in mascot.pair_grid())
    # the Mac app's menu bar icon, in Swift: the same drawing without its eyes
    swift = (ROOT / "src" / "cc_profiles" / "app" / "main.swift").read_text()
    grid = re.findall(r'"([.#]{12})"', re.search(r"let grid = \[(.*?)\]", swift, re.S).group(1))
    assert grid == [row.replace("l", "#").replace("o", ".") for row in mascot.DRAWING]
    # no colour of the old orange mascot is left in what the page, the site or the apps show
    for path in ("src/cc_profiles/static/app.css", "docs/assets/site.css", "src/cc_profiles/static/index.html",
                 "src/cc_profiles/app/main.swift", "docs/assets/social-preview.html"):
        text = (ROOT / path).read_text().lower()
        assert not any(c in text for c in ("d97757", "e9a98c", "8a4a33", "c2410c", "fb8a4c", "217, 119, 87")), path
