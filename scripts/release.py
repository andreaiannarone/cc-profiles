#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Andrea Iannarone
"""Release cc-profiles: from a clean main to the new version on PyPI.

    python scripts/release.py 0.4.4 --dry-run   # print every step, change nothing
    python scripts/release.py 0.4.4
    python scripts/release.py resume            # finish a release that stopped half way

Checks that main is clean and up to date and that CHANGELOG.md has something under
## [Unreleased]; bumps the version in src/cc_profiles/__init__.py and
plugin/.claude-plugin/plugin.json, dates the CHANGELOG section and rebuilds the docs
site's What's new page (docs/changelog.md) and the app's release notes
(src/cc_profiles/static/whatsnew.json) from it; opens the
"Release <v>" pull request, waits for its checks and squash-merges it; tags v<v>,
waits for the Release workflow and for the wheel on PyPI; points the Homebrew formula
in the tap to the new version; deletes the release branch.
A check GitHub cancelled (a job it left in the queue until it gave up) is started again,
on the release pull request and in the Release workflow alike; a failed one stops the release. When `gh run watch` loses track of the Release workflow
(GitHub answering with a server error), the run's status decides and it is watched again.
After a stop, `resume` goes on from the open release pull request, or from the merged one:
every step from the merge on skips what is already done.
Needs git and an authenticated gh. Standard library only.
"""

import argparse
import base64
import datetime
import difflib
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INIT = os.path.join("src", "cc_profiles", "__init__.py")
PLUGIN = os.path.join("plugin", ".claude-plugin", "plugin.json")
CHANGELOG = "CHANGELOG.md"
DOCS_CHANGELOG = os.path.join("docs", "changelog.md")
WHATSNEW = os.path.join("src", "cc_profiles", "static", "whatsnew.json")
PYPI_SIMPLE = "https://pypi.org/simple/cc-profiles/"
TAP = "andreaiannarone/homebrew-cc-profiles"   # the Homebrew tap: brew install andreaiannarone/cc-profiles/cc-profiles
TAP_FORMULA = "Formula/cc-profiles.rb"
PR_BODY = "Bump the version to {v}, date the CHANGELOG section and rebuild the release notes from it."
CHECKS_APPEAR_TIMEOUT = 60      # seconds before pushing an empty "Trigger CI" commit
RUN_APPEAR_TIMEOUT = 180        # seconds for the Release workflow run to show up
PYPI_TIMEOUT = 15 * 60
CHECK_RERUNS = 2                # times the cancelled checks of a pull request are started again
RUN_RERUNS = 2                  # times the cancelled jobs of the Release workflow are started again
WATCH_TRIES = 20                # times the Release workflow is watched again after GitHub failed to answer
RELEASE_BRANCH_RE = re.compile(r"^release-(\d+\.\d+\.\d+)$")
VERSION_RE = re.compile(r"^\d+\.\d+\.\d+$")


class ReleaseError(Exception):
    pass


# --- pure helpers (tested in tests/test_release.py) ---------------------------
def version_key(v):
    """(major, minor, patch) of an x.y.z version; anything else is an error."""
    if not VERSION_RE.match(v or ""):
        raise ReleaseError(f"Not a version: {v!r}. Use x.y.z, e.g. 0.4.4.")
    return tuple(int(x) for x in v.split("."))


def is_newer(new, old):
    return version_key(new) > version_key(old)


def next_version(v):
    """The version after v in this project's numbering: only the last number moves, up to
    9, then the one before it (0.4.8 -> 0.4.9 -> 0.5.0; 0.9.9 -> 1.0.0)."""
    major, minor, patch = version_key(v)
    if patch < 9:
        return f"{major}.{minor}.{patch + 1}"
    if minor < 9:
        return f"{major}.{minor + 1}.0"
    return f"{major + 1}.0.0"


def read_version(init_text):
    m = re.search(r'^__version__ = "([^"]+)"', init_text, re.M)
    if not m:
        raise ReleaseError(f"No __version__ in {INIT}.")
    return m.group(1)


def bump_init(init_text, new):
    return re.sub(r'^__version__ = "[^"]+"', f'__version__ = "{new}"', init_text, count=1, flags=re.M)


def bump_plugin(plugin_text, new):
    """Change only the version value, keeping the file's formatting."""
    if "version" not in json.loads(plugin_text):
        raise ReleaseError(f"No version in {PLUGIN}.")
    return re.sub(r'("version"\s*:\s*")[^"]*(")', lambda m: m.group(1) + new + m.group(2), plugin_text, count=1)


def plugin_version(plugin_text):
    return json.loads(plugin_text).get("version")


def unreleased_notes(changelog):
    """The text under ## [Unreleased], up to the next ## section (stripped)."""
    m = re.search(r"^## \[Unreleased\][^\n]*\n(.*?)(?=^## \[|^\[[^\]]+\]: |\Z)", changelog, re.M | re.S)
    if not m:
        raise ReleaseError(f"{CHANGELOG} has no ## [Unreleased] section.")
    return m.group(1).strip()


def rewrite_changelog(changelog, new, prev, date):
    """Date the Unreleased entries as ## [new] - date (Unreleased stays, empty) and update
    the compare links at the bottom. Older entries are left as they are."""
    if not unreleased_notes(changelog):
        raise ReleaseError(f"Nothing under ## [Unreleased] in {CHANGELOG}: add the changes first.")
    if re.search(r"^## \[" + re.escape(new) + r"\]", changelog, re.M):
        raise ReleaseError(f"{CHANGELOG} already has a section for {new}.")
    text = re.sub(r"^## \[Unreleased\][^\n]*\n+", f"## [Unreleased]\n\n## [{new}] - {date}\n\n", changelog,
                  count=1, flags=re.M)
    link = re.search(r"^\[Unreleased\]: (\S+)/compare/v([^.\s][^\s]*?)\.\.\.HEAD$", text, re.M)
    if not link:
        raise ReleaseError(f"No [Unreleased]: …/compare/v<version>...HEAD link at the bottom of {CHANGELOG}.")
    base, linked = link.group(1), link.group(2)
    if linked != prev:
        raise ReleaseError(f"The [Unreleased] link compares from v{linked}, but the current version is {prev}.")
    new_links = f"[Unreleased]: {base}/compare/v{new}...HEAD\n[{new}]: {base}/compare/v{prev}...v{new}"
    return text[:link.start()] + new_links + text[link.end():]


def docs_changelog(changelog):
    """The docs site's What's new page: the released sections of CHANGELOG.md (Unreleased
    is left out, the site shows what you can install), with Added/Changed/Fixed as bold lines
    so On this page lists one entry per version. Rebuilt at every release."""
    start = re.search(r"^## \[(?!Unreleased\])", changelog, re.M)
    body = changelog[start.start():] if start else ""
    body = re.sub(r"^\[Unreleased\]: \S+\n", "", body, flags=re.M)
    body = re.sub(r"^### (.+)$", r"**\1**", body, flags=re.M)
    return ("<!-- Built by scripts/release.py from CHANGELOG.md: do not edit, edit CHANGELOG.md. -->\n"
            "# What's new\n\n"
            "Every release of cc-profiles, newest first. To update, use **Update to …** in the app "
            "(see [Health and About](guides/health.md)) or run the [install script](getting-started.md#install) again.\n\n"
            + body.rstrip() + "\n")


def whatsnew(changelog, keep=10):
    """The release notes the app shows after an update (static/whatsnew.json): the last
    `keep` released versions of CHANGELOG.md, as sections of bullet items in Markdown."""
    releases = []
    for m in re.finditer(r"^## \[(\d[^\]]*)\] - (\S+)\n(.*?)(?=^## \[|^\[[^\]]+\]: |\Z)", changelog, re.M | re.S):
        sections = []
        for line in m.group(3).splitlines():
            if line.startswith("### "):
                sections.append({"title": line[4:].strip(), "items": []})
            elif line.startswith("- ") and sections:
                sections[-1]["items"].append(line[2:].strip())
            elif line.startswith("  ") and line.strip() and sections and sections[-1]["items"]:
                sections[-1]["items"][-1] += " " + line.strip()  # a wrapped or nested line
        releases.append({"version": m.group(1), "date": m.group(2), "sections": sections})
        if len(releases) == keep:
            break
    return json.dumps({"releases": releases}, indent=1, ensure_ascii=False) + "\n"


def pr_number(url):
    m = re.search(r"/pull/(\d+)", url or "")
    if not m:
        raise ReleaseError(f"Could not read the pull request number from: {url!r}")
    return int(m.group(1))


def wheel_listed(html, version):
    return re.search(r"cc_profiles-" + re.escape(version) + r"-[^\"'#<>\s]*\.whl", html) is not None


# --- running commands ---------------------------------------------------------
def check_problems(checks):
    """From `gh pr checks --json name,bucket,state,link`: (names of the failed checks, names of
    the cancelled ones, ids of the workflow runs the cancelled ones belong to)."""
    failed, cancelled, runs = [], [], set()
    for c in checks:
        if c.get("bucket") == "cancel" or str(c.get("state", "")).upper() == "CANCELLED":
            cancelled.append(c.get("name", "?"))
            m = re.search(r"/actions/runs/(\d+)", c.get("link") or "")
            if m:
                runs.add(m.group(1))
        elif c.get("bucket") == "fail":
            failed.append(c.get("name", "?"))
    return sorted(failed), sorted(cancelled), sorted(runs)


def job_problems(jobs):
    """From the `jobs` of GitHub's /actions/runs/<id>/jobs: (names of the failed jobs, names of the
    cancelled ones). Skipped jobs (after a cancelled one they depend on) count as neither."""
    failed = sorted(j.get("name", "?") for j in jobs if j.get("conclusion") in ("failure", "timed_out"))
    cancelled = sorted(j.get("name", "?") for j in jobs if j.get("conclusion") == "cancelled")
    return failed, cancelled


def open_release(prs):
    """(number, version) of the open release pull request in `gh pr list --json number,headRefName`, or None."""
    for pr in prs:
        m = RELEASE_BRANCH_RE.match(pr.get("headRefName", ""))
        if m:
            return pr["number"], m.group(1)
    return None


class Releaser:
    def __init__(self, root, dry_run, out=sys.stdout):
        self.root, self.dry, self.out = root, dry_run, out
        self.force_version = False
        self.started = False  # the release pull request exists: a stop can be resumed
        self.step_no = 0

    def say(self, text=""):
        print(text, file=self.out, flush=True)

    def step(self, title):
        self.step_no += 1
        self.say(f"\n== {self.step_no}. {title}")

    def run(self, cmd, capture=False, readonly=False, check=True):
        """Run a command in the repository. In a dry run only read-only commands run."""
        self.say("$ " + " ".join(shlex.quote(c) for c in cmd))
        if self.dry and not readonly:
            return ""
        try:
            r = subprocess.run(cmd, cwd=self.root, text=True, capture_output=capture)
        except OSError as e:
            if self.dry:
                self.say(f"  (could not run: {e})")
                return None
            raise ReleaseError(f"Could not run {cmd[0]}: {e}")
        if r.returncode != 0 and check:
            detail = (r.stderr or r.stdout or "").strip() if capture else ""
            if self.dry:
                self.say(f"  (exit {r.returncode}{': ' + detail.splitlines()[-1] if detail else ''})")
                return None
            raise ReleaseError(f"{' '.join(cmd)} ended with code {r.returncode}" + (f": {detail}" if detail else ""))
        return (r.stdout or "").strip() if capture else ""

    def check(self, ok, message):
        """A failed check stops a real run; a dry run reports it and goes on."""
        if ok:
            return
        if self.dry:
            self.say(f"  ! {message} (a real run would stop here)")
            return
        raise ReleaseError(message)

    def read(self, rel):
        with open(os.path.join(self.root, rel)) as f:
            return f.read()

    def write(self, rel, old, new):
        if self.dry:
            self.say(f"would edit {rel}:")
            for line in difflib.unified_diff(old.splitlines(), new.splitlines(), f"a/{rel}", f"b/{rel}", lineterm="", n=1):
                self.say("  " + line)
            return
        self.say(f"edit {rel}")
        with open(os.path.join(self.root, rel), "w") as f:
            f.write(new)

    def wait(self, seconds):
        if not self.dry:
            time.sleep(seconds)

    # --- the release ------------------------------------------------------------
    def release(self, new, date):
        branch = f"release-{new}"
        init, plugin, changelog = self.read(INIT), self.read(PLUGIN), self.read(CHANGELOG)
        prev = read_version(init)

        self.step("Check the repository")
        if not is_newer(new, prev):
            raise ReleaseError(f"{new} is not greater than the current version {prev}.")
        if new != next_version(prev) and not self.force_version:
            raise ReleaseError(f"The version after {prev} is {next_version(prev)}, not {new}: versions move one step "
                               "at a time (see CONTRIBUTING). Pass --force-version to release it anyway.")
        self.say(f"version: {prev} -> {new}")
        if plugin_version(plugin) != prev:
            raise ReleaseError(f"{PLUGIN} has version {plugin_version(plugin)}, {INIT} has {prev}: fix them first.")
        if not unreleased_notes(changelog):
            raise ReleaseError(f"Nothing under ## [Unreleased] in {CHANGELOG}: add the changes first.")
        new_changelog = rewrite_changelog(changelog, new, prev, date)
        current = self.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], capture=True, readonly=True)
        self.check(current == "main", f"Not on main (on {current or 'unknown'}): git switch main")
        status = self.run(["git", "status", "--porcelain"], capture=True, readonly=True)
        self.check(status == "", "The working tree has changes: commit or stash them first")
        self.run(["git", "fetch", "origin", "main"])
        head = self.run(["git", "rev-parse", "HEAD"], capture=True, readonly=True)
        remote = self.run(["git", "rev-parse", "origin/main"], capture=True, readonly=True)
        self.check(head is not None and head == remote, "main is not the same as origin/main: git pull (or push) first")
        self.run(["gh", "auth", "status"], capture=True, readonly=True)

        self.step(f"Bump the version to {new} and date the CHANGELOG section")
        self.write(INIT, init, bump_init(init, new))
        self.write(PLUGIN, plugin, bump_plugin(plugin, new))
        self.write(CHANGELOG, changelog, new_changelog)
        old_docs = self.read(DOCS_CHANGELOG) if os.path.exists(os.path.join(self.root, DOCS_CHANGELOG)) else ""
        self.write(DOCS_CHANGELOG, old_docs, docs_changelog(new_changelog))
        old_notes = self.read(WHATSNEW) if os.path.exists(os.path.join(self.root, WHATSNEW)) else ""
        self.write(WHATSNEW, old_notes, whatsnew(new_changelog))

        self.step("Open the release pull request")
        self.run(["git", "switch", "-c", branch])
        self.run(["git", "add", INIT, PLUGIN, CHANGELOG, DOCS_CHANGELOG, WHATSNEW])
        self.run(["git", "commit", "-m", f"Release {new}"])
        self.run(["git", "push", "-u", "origin", branch])
        url = self.run(["gh", "pr", "create", "--base", "main", "--head", branch, "--title", f"Release {new}",
                        "--body", PR_BODY.format(v=new)], capture=True)
        number = pr_number(url) if not self.dry else "<n>"
        self.started = True
        self.say(f"pull request: {url or '#' + str(number)}")

        self.step("Wait for the checks")
        if self.dry:  # show the fallback too
            self.checks_appear(number)
            self.say(f"  if none is listed after {CHECKS_APPEAR_TIMEOUT} s (it happens), an empty commit starts them:")
            self.run(["git", "commit", "--allow-empty", "-m", "Trigger CI"])
            self.run(["git", "push"])
        elif not self.checks_appear(number):
            self.say(f"No checks after {CHECKS_APPEAR_TIMEOUT} s: pushing an empty commit to start them")
            self.run(["git", "commit", "--allow-empty", "-m", "Trigger CI"])
            self.run(["git", "push"])
            if not self.checks_appear(number) and not self.dry:
                raise ReleaseError(f"Still no checks on pull request #{number}: look at it on GitHub.")
        self.merge(new, number)
        self.publish(new)

    def resume(self):
        """Finish a release that stopped half way: from its open pull request (wait for the
        checks, merge), or from the merged one (the version on origin/main)."""
        self.step("Find the release to finish")
        status = self.run(["git", "status", "--porcelain"], capture=True, readonly=True)
        self.check(status == "", "The working tree has changes: commit or stash them first")
        self.run(["gh", "auth", "status"], capture=True, readonly=True)
        self.run(["git", "fetch", "origin", "main"])
        out = self.run(["gh", "pr", "list", "--state", "open", "--json", "number,headRefName", "--limit", "100"],
                       capture=True, readonly=True)
        try:
            found = open_release(json.loads(out or "[]"))
        except ValueError:
            found = None
        self.started = True
        if found:
            number, new = found
            self.say(f"pull request #{number} (Release {new}) is open: waiting for its checks, then merging it")
            self.step("Wait for the checks")
            # A pull request opened a moment ago has no checks yet: merging then fails on the branch rules
            if not self.checks_appear(number) and not self.dry:
                raise ReleaseError(f"No checks on pull request #{number} after {CHECKS_APPEAR_TIMEOUT} s: "
                                   "push an empty commit to its branch to start them, then resume again.")
            self.merge(new, number)
        else:
            init = self.run(["git", "show", f"origin/main:{INIT.replace(os.sep, '/')}"], capture=True, readonly=True)
            new = read_version(init) if init else "<version on origin/main>"
            self.say(f"no release pull request is open: finishing {new}, the version on origin/main")
            self.run(["git", "switch", "main"])
            self.run(["git", "pull", "--ff-only", "origin", "main"])
        self.publish(new)

    def merge(self, new, number):
        self.wait_for_checks(number)

        self.step("Merge the pull request")
        self.run(["gh", "pr", "merge", str(number), "--squash", "--subject", f"Release {new} (#{number})", "--body", ""])
        self.run(["git", "switch", "main"])
        self.run(["git", "pull", "--ff-only", "origin", "main"])

    def wait_for_checks(self, number):
        """Wait for every check of the pull request. `gh pr checks --watch` also ends well when a
        check was cancelled, so read them afterwards: the cancelled ones (GitHub gives up on a job
        left 15 minutes in the queue) are started again, a failed one stops the release."""
        watch = ["gh", "pr", "checks", str(number), "--watch", "--interval", "10"]
        listing = ["gh", "pr", "checks", str(number), "--json", "name,bucket,state,link"]
        if self.dry:
            self.run(watch)
            self.run(listing)
            self.say(f"  (a failed check stops the release; cancelled ones are started again, {CHECK_RERUNS} times at most:)")
            self.run(["gh", "run", "rerun", "<run id>", "--failed"])
            return
        for attempt in range(CHECK_RERUNS + 1):
            self.run(watch, check=False)
            try:
                listed = json.loads(self.run(listing, capture=True, check=False) or "[]")
                failed, cancelled, runs = check_problems(listed)
            except ValueError:
                raise ReleaseError(f"Could not read the checks of pull request #{number}: look at it on GitHub.")
            if failed:
                raise ReleaseError(f"Failed checks on pull request #{number}: {', '.join(failed)}.")
            if not listed:  # `gh pr checks --watch` ends at once when nothing is reported yet
                raise ReleaseError(f"No checks on pull request #{number}: look at it on GitHub.")
            if not cancelled:
                return
            if attempt == CHECK_RERUNS or not runs:
                raise ReleaseError(f"Cancelled checks on pull request #{number}: {', '.join(cancelled)}. "
                                   "Run them again on GitHub.")
            self.say(f"Cancelled by GitHub: {', '.join(cancelled)}. Starting them again")
            for run_id in runs:
                self.run(["gh", "run", "rerun", run_id, "--failed"])
            self.wait(15)

    def publish(self, new):
        """From the merged release on main to PyPI and the tap. Skips what is already done."""
        branch, tag = f"release-{new}", f"v{new}"
        self.step(f"Tag {tag} and publish")
        pushed = self.run(["git", "ls-remote", "--tags", "origin", f"refs/tags/{tag}"], capture=True, readonly=True, check=False)
        if pushed and not self.dry:
            self.say(f"{tag} is already on origin")
        else:
            if self.dry or not self.run(["git", "tag", "--list", tag], capture=True, readonly=True):
                self.run(["git", "tag", tag])
            self.run(["git", "push", "origin", tag])
        run_id = self.release_run(tag)
        self.watch_run(run_id)

        self.step(f"Wait for cc-profiles {new} on PyPI")
        self.wait_for_pypi(new)

        self.step("Update the Homebrew tap")
        try:
            self.update_tap(new)
        except (ReleaseError, OSError, ValueError, KeyError) as e:  # PyPI has it already: only warn
            self.say(f"  ! The tap was not updated ({e}). By hand: python3 scripts/homebrew_formula.py {new} "
                     f"> {TAP_FORMULA} in a clone of {TAP}, then commit and push.")

        self.step("Delete the release branch")
        if self.dry or self.run(["git", "branch", "--list", branch], capture=True, readonly=True):
            self.run(["git", "branch", "-D", branch])
        self.delete_remote_branch(branch)

        self.say(f"\ncc-profiles {new} is on PyPI. To upgrade:")
        self.say("  pipx upgrade cc-profiles      # or: uv tool upgrade cc-profiles, brew upgrade cc-profiles")
        self.say("  cc-profiles restart           # or /cc-profiles restart in Claude Code")
        self.say("or click Check for updates in the app's About panel.")

    def update_tap(self, new):
        """Write the formula for `new` (its sdist URL and SHA-256 from PyPI) in the tap repository,
        through GitHub's contents API: no clone needed."""
        path = f"repos/{TAP}/contents/{TAP_FORMULA}"
        if self.dry:
            self.say(f"GET https://pypi.org/pypi/cc-profiles/{new}/json for the sdist URL and SHA-256")
            self.run(["gh", "api", path, "--jq", ".sha"])
            self.run(["gh", "api", "-X", "PUT", path, "-f", f"message=cc-profiles {new}", "-F", "content=@<formula>", "-f", "sha=<sha>"])
            return
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import homebrew_formula
        text = homebrew_formula.formula(new)
        current = self.run(["gh", "api", path, "--jq", ".content"], capture=True, check=False)
        try:
            same = base64.b64decode(current or "").decode() == text
        except ValueError:
            same = False
        if same:
            self.say(f"{TAP_FORMULA} in {TAP} already installs {new}")
            return
        sha = self.run(["gh", "api", path, "--jq", ".sha"], capture=True)
        with tempfile.NamedTemporaryFile("w", suffix=".b64", delete=False) as f:
            f.write(base64.b64encode(text.encode()).decode())
        try:
            self.run(["gh", "api", "-X", "PUT", path, "-f", f"message=cc-profiles {new}", "-F", f"content=@{f.name}",
                      "-f", f"sha={sha}"], capture=True)
        finally:
            os.unlink(f.name)
        self.say(f"{TAP_FORMULA} in {TAP} now installs {new}")

    def delete_remote_branch(self, branch):
        """Delete the branch on origin, unless GitHub already did when it merged the pull request."""
        try:
            listed = self.run(["git", "ls-remote", "--heads", "origin", branch], capture=True)
        except ReleaseError as e:  # origin not reachable: try the delete anyway, it only warns
            self.say(f"  ({e})")
            listed = None
        if self.dry:
            self.say("  (then deleted only if listed: GitHub usually deletes a merged branch by itself)")
        elif listed == "":
            self.say(f"{branch} is already gone from origin (deleted when the pull request was merged): nothing to delete")
            return
        self.run(["git", "push", "origin", "--delete", branch], check=False)

    def checks_appear(self, number):
        """Whether GitHub reports any check on the pull request within the timeout."""
        cmd = ["gh", "pr", "checks", str(number), "--json", "name"]
        if self.dry:
            self.run(cmd, readonly=False)
            self.say(f"  (repeated every 5 s for up to {CHECKS_APPEAR_TIMEOUT} s, until a check is listed)")
            return True
        deadline = time.time() + CHECKS_APPEAR_TIMEOUT
        while time.time() < deadline:
            out = self.run(cmd, capture=True, check=False)
            try:
                if json.loads(out or "[]"):
                    return True
            except ValueError:
                pass
            time.sleep(5)
        return False

    def watch_run(self, run_id):
        """Wait for the Release workflow run to succeed. `gh run watch` gives up when GitHub answers
        with a server error (a 502 while it reads the jobs) though the run goes on: then the run's own
        status decides, and an unfinished run is watched again. A run that ended because GitHub
        cancelled a job (one it left 15 minutes in the queue, waiting for a macOS runner) and none
        failed is started again, like the checks of the pull request; a failed job stops the release."""
        watch = ["gh", "run", "watch", str(run_id), "--exit-status", "--interval", "15"]
        if self.dry:
            self.run(watch)
            self.say(f"  (if GitHub fails to answer, the run's status is read and it is watched again, {WATCH_TRIES} times at most;")
            self.say(f"  jobs GitHub cancelled are started again, {RUN_RERUNS} times at most:)")
            self.run(["gh", "run", "rerun", str(run_id), "--failed"])
            return
        reruns = 0
        for _ in range(WATCH_TRIES):
            self.run(watch, check=False)
            out = self.run(["gh", "api", f"repos/{{owner}}/{{repo}}/actions/runs/{run_id}"], capture=True, check=False)
            try:
                run = json.loads(out or "{}")
            except ValueError:
                run = {}
            if run.get("status") == "completed":
                if run.get("conclusion") == "success":
                    return
                stop = ReleaseError(f"The Release workflow ended with {run.get('conclusion')}: look at run {run_id} on GitHub, "
                                    "then finish with: python scripts/release.py resume")
                out = self.run(["gh", "api", f"repos/{{owner}}/{{repo}}/actions/runs/{run_id}/jobs"], capture=True, check=False)
                try:
                    failed, cancelled = job_problems(json.loads(out or "{}").get("jobs") or [])
                except (ValueError, AttributeError):
                    raise stop
                if failed or not cancelled:
                    raise stop
                if reruns == RUN_RERUNS:
                    raise ReleaseError(f"GitHub cancelled {', '.join(cancelled)} in the Release workflow {RUN_RERUNS + 1} times "
                                       f"(no runner free?): start run {run_id} again on GitHub later, "
                                       "then finish with: python scripts/release.py resume")
                reruns += 1
                self.say(f"Cancelled by GitHub in the Release workflow: {', '.join(cancelled)}. Starting them again")
                self.run(["gh", "run", "rerun", str(run_id), "--failed"])
                self.wait(15)
                continue
            self.say(f"  the Release workflow is {run.get('status') or 'not readable'} (GitHub may have failed to answer): watching it again")
            self.wait(30)
        raise ReleaseError(f"Could not follow the Release workflow (run {run_id}): when it has succeeded on GitHub, "
                           "finish with: python scripts/release.py resume")

    def release_run(self, tag):
        """The id of the Release workflow run started by the tag."""
        cmd = ["gh", "run", "list", "--workflow", "release.yml", "--branch", tag, "--json", "databaseId", "--limit", "1"]
        if self.dry:
            self.run(cmd)
            self.say(f"  (repeated every 5 s for up to {RUN_APPEAR_TIMEOUT} s, until the run for {tag} is listed)")
            return "<run id>"
        deadline = time.time() + RUN_APPEAR_TIMEOUT
        while time.time() < deadline:
            out = self.run(cmd, capture=True, check=False)
            try:
                runs = json.loads(out or "[]")
            except ValueError:
                runs = []
            if runs:
                return runs[0]["databaseId"]
            time.sleep(5)
        raise ReleaseError(f"No Release workflow run for {tag} after {RUN_APPEAR_TIMEOUT} s: look at GitHub Actions.")

    def wait_for_pypi(self, new):
        self.say(f"GET {PYPI_SIMPLE} (Cache-Control: no-cache) until cc_profiles-{new}-*.whl is listed, "
                 f"every 20 s for up to {PYPI_TIMEOUT // 60} min")
        if self.dry:
            return
        deadline = time.time() + PYPI_TIMEOUT
        while True:
            try:
                req = urllib.request.Request(PYPI_SIMPLE, headers={"Cache-Control": "no-cache",
                                                                   "Accept": "text/html"})
                with urllib.request.urlopen(req, timeout=30) as r:
                    if wheel_listed(r.read().decode("utf-8", "replace"), new):
                        self.say(f"cc-profiles {new} is on PyPI")
                        return
            except OSError as e:
                self.say(f"  ({e})")
            if time.time() > deadline:
                raise ReleaseError(f"The wheel for {new} is not on {PYPI_SIMPLE} after {PYPI_TIMEOUT // 60} min.")
            time.sleep(20)


def main(argv=None, out=sys.stdout):
    ap = argparse.ArgumentParser(description="Release a new version of cc-profiles.")
    ap.add_argument("version", help='the new version, x.y.z, "next" for the one after the current version, '
                                    'or "resume" to finish a release that stopped half way')
    ap.add_argument("--force-version", action="store_true", help="allow a version that is not the next one")
    ap.add_argument("--dry-run", action="store_true", help="print every step and command, change nothing")
    ap.add_argument("--root", default=ROOT, help=argparse.SUPPRESS)  # tests: a copy of the release files
    ap.add_argument("--date", default=None, help=argparse.SUPPRESS)  # tests: a fixed date
    args = ap.parse_args(argv)
    date = args.date or datetime.date.today().isoformat()
    rel = Releaser(args.root, args.dry_run, out)
    if args.dry_run:
        rel.say("Dry run: nothing is changed, only read-only commands run.")
    rel.force_version = args.force_version
    try:
        version = args.version
        if version == "resume":
            rel.resume()
            return 0
        if version == "next":
            version = next_version(read_version(rel.read(INIT)))
            rel.say(f"next version: {version}")
        version_key(version)
        rel.release(version, date)
    except ReleaseError as e:
        print(f"\nRelease stopped: {e}", file=sys.stderr)
        if rel.started:
            print("When the cause is fixed, finish it with: python scripts/release.py resume", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
