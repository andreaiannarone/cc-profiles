# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Andrea Iannarone
"""cc-profiles: a GitHub account per profile."""

import json
import os
import re
import shlex
import subprocess
import time
import urllib.parse
import urllib.request

from .core import (HOME, ApiError, Backup, file_sig, find_tool, folder_missing, load_settings, pretty, profile, profiles, read_json,
                   session_hint, tool_env, write_json, write_text)
from .settings import save_settings_file, settings_files, shared_note

# ---------------------------------------------------------------------------
# GitHub accounts
# ---------------------------------------------------------------------------
# The GitHub CLI keeps its sign-in in a config folder (~/.config/gh, or the one in GH_CONFIG_DIR):
# hosts.yml lists the users signed in there and the active one; the tokens are in the system
# keychain under each user's name. Every profile has a folder of its own: Default uses
# ~/.config/gh (the same as your terminal), ~/.claude-<id> uses ~/.config/gh-<id> through
# GH_CONFIG_DIR in the "env" of its settings.json, which Claude Code passes to every command it
# runs; git follows when its credential helper is `gh auth git-credential` (`gh auth setup-git`).
# Picking an account makes it the active user of the profile's folder: any user signed in in
# some folder works, because the keychain finds the token by the name. A profile's folder lists
# only the account it uses (restrict_folder()), so a session there sees no other account to
# switch to; the others stay listed in Default's folder (your terminal's: left as it is) or in
# the accounts folder. GIT_AUTHOR_* and
# GIT_COMMITTER_* set who the commits are by: every profile has them, filled in from its account
# when left empty (suggested_identity()). cc-profiles never reads a token, and never copies a
# token line (gh's insecure storage writes them in hosts.yml).
GH_HOST = "github.com"
GH_ENV = "GH_CONFIG_DIR"
GIT_ENV = {"name": ("GIT_AUTHOR_NAME", "GIT_COMMITTER_NAME"), "email": ("GIT_AUTHOR_EMAIL", "GIT_COMMITTER_EMAIL")}
EMAIL = re.compile(r"[^@\s]+@[^@\s]+")
USER = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}")  # GitHub user names
TOKEN_LINE = re.compile(r"^\s*[A-Za-z_]*token[A-Za-z_]*\s*:", re.I)


def gh_binary():
    """The GitHub CLI, or None. CC_PROFILES_GH_BINARY: a fake gh in tests, never the computer's."""
    return os.environ.get("CC_PROFILES_GH_BINARY") or find_tool("gh")


def gh_default_dir():
    xdg = os.environ.get("XDG_CONFIG_HOME")
    return os.path.join(xdg, "gh") if xdg else os.path.join(HOME, ".config", "gh")


def is_default(prof):
    return os.path.realpath(prof["dir_abs"]) == os.path.realpath(os.path.join(HOME, ".claude"))


def own_folder(prof):
    """The GitHub CLI folder that belongs to a profile."""
    return gh_default_dir() if is_default(prof) else os.path.join(HOME, ".config", f"gh-{prof['id']}")


def hosts_lines(folder):
    try:
        with open(os.path.join(folder, "hosts.yml")) as f:
            return f.read().splitlines()
    except OSError:
        return []


def github_block(lines):
    """(start, end, indent) of the github.com entry in hosts.yml lines, or None."""
    for i, line in enumerate(lines):
        if line.rstrip() in (GH_HOST + ":", f'"{GH_HOST}":', f"'{GH_HOST}':"):
            end = next((j for j in range(i + 1, len(lines)) if lines[j] and not lines[j][0].isspace()), len(lines))
            indent = min((len(l) - len(l.lstrip()) for l in lines[i + 1:end] if l.strip()), default=4)
            return i, end, indent
    return None


def parse_users(lines):
    """(active user or None, every user signed in, whether a token is written in the file)."""
    block = github_block(lines)
    if not block:
        return None, [], False
    start, end, indent = block
    active, users, in_users = None, [], False
    for line in lines[start + 1:end]:
        depth, text = len(line) - len(line.lstrip()), line.strip()
        if not text:
            continue
        if depth == indent:
            in_users = text == "users:"
            if text.startswith("user:"):
                active = text.split(":", 1)[1].strip().strip("'\"") or None
        elif in_users and text.endswith(":") and USER.fullmatch(text[:-1].strip("'\"")):
            users.append(text[:-1].strip("'\""))
    if active and active not in users:
        users.append(active)
    return active, users, any(TOKEN_LINE.match(l) for l in lines[start + 1:end])


def gh_users(folder):
    return parse_users(hosts_lines(folder))


def gh_user(folder):
    """The github.com user a folder is signed in as, or None."""
    return gh_users(folder)[0]


def with_active_user(lines, user):
    """hosts.yml lines with user signed in and active on github.com (no token is added)."""
    lines = list(lines)
    block = github_block(lines)
    if not block:
        return lines + [f"{GH_HOST}:", "    git_protocol: https", "    users:", f"        {user}:", f"    user: {user}"]
    start, end, indent = block
    pad = " " * indent
    if user not in parse_users(lines)[1]:
        at = next((i for i in range(start + 1, end) if lines[i] == pad + "users:"), None)
        new = [pad * 2 + f"{user}:"] if at is not None else [pad + "users:", pad * 2 + f"{user}:"]
        at = at + 1 if at is not None else start + 1
        lines[at:at] = new
        end += len(new)
    at = next((i for i in range(start + 1, end) if lines[i].startswith(pad + "user:")), None)
    if at is None:
        lines.insert(end, pad + f"user: {user}")
    else:
        lines[at] = pad + f"user: {user}"
    return lines


def profile_env(prof):
    """The profile's "env" from its settings files, and which file each key comes from (local wins)."""
    f = settings_files(prof)
    env, where = {}, {}
    for which in ("settings", "local"):
        data, _ = load_settings(f[which])
        for k, v in (data.get("env") if isinstance(data.get("env"), dict) else {}).items():
            env[k], where[k] = v, which
    return env, where


def used_folder(prof):
    """The folder a profile's Claude Code sessions use now: its GH_CONFIG_DIR, or the default one."""
    d = profile_env(prof)[0].get(GH_ENV)
    return os.path.expanduser(d) if isinstance(d, str) and d else gh_default_dir()


def profile_github(prof):
    folder = used_folder(prof)
    return {"user": gh_user(folder), "dir": pretty(folder)}


def shares_settings(prof):
    return not is_default(prof) and os.path.islink(settings_files(prof)["settings"])


def set_up(prof):
    """Whether the profile uses its own folder (or cannot have one: its settings.json is shared)."""
    if is_default(prof) or shares_settings(prof):
        return True
    own = own_folder(prof)
    return os.path.isdir(own) and os.path.realpath(used_folder(prof)) == os.path.realpath(own)


def accounts_folder():
    """Where Add account signs in: a folder no profile uses, so adding an account changes none."""
    return os.path.join(HOME, ".config", "gh-accounts")


def all_folders():
    """Every profile's folder, then the accounts folder: (folder, profile or None)."""
    out, seen = [], set()
    for p in profiles():
        f = own_folder(p)
        if os.path.realpath(f) not in seen:
            seen.add(os.path.realpath(f))
            out.append((f, p))
    if os.path.realpath(accounts_folder()) not in seen:
        out.append((accounts_folder(), None))
    return out


def account_list():
    """Every GitHub account signed in on this computer: where, which profiles use it, and whether its
    token is written in a hosts.yml (gh's insecure storage) instead of the keychain."""
    accounts = {}
    for folder, _ in all_folders():
        _, users, insecure = gh_users(folder)
        for u in users:
            a = accounts.setdefault(u, {"user": u, "folders": [], "used_by": [], "insecure": False})
            a["folders"].append(pretty(folder))
            a["insecure"] = a["insecure"] or insecure
    for p in profiles():
        if shares_settings(p):
            continue
        active = gh_user(used_folder(p))
        if active in accounts:
            accounts[active]["used_by"].append(p["label"])
    return list(accounts.values())


def known_users():
    """Accounts with their token in the keychain: any of them can become a profile's account
    without signing in again."""
    return [a["user"] for a in account_list() if not a["insecure"]]


def without_user(lines, user):
    """hosts.yml lines without user in the github.com users; if it was the active one, the next user
    signed in there becomes active (or no one)."""
    block = github_block(lines)
    if not block:
        return list(lines)
    start, end, indent = block
    out, skip_deeper = lines[:start + 1], None
    in_users = False
    for line in lines[start + 1:end]:
        depth, text = len(line) - len(line.lstrip()), line.strip()
        if skip_deeper is not None and (not text or depth > skip_deeper):
            continue
        skip_deeper = None
        if depth == indent:
            in_users = text == "users:"
        elif in_users and text.rstrip(":").strip("'\"") == user and text.endswith(":"):
            skip_deeper = depth
            continue
        out.append(line)
    out += lines[end:]
    rest = [u for u in parse_users(out)[1] if u != user]
    start, end, _ = github_block(out)
    pad = " " * indent
    for i in range(start + 1, end):
        if out[i].startswith(pad + "user:") and out[i].split(":", 1)[1].strip().strip("'\"") == user:
            if rest:
                out[i] = pad + f"user: {rest[0]}"
            else:
                del out[i]
            break
    return out


def with_user(lines, user):
    """hosts.yml lines with user signed in on github.com; the active user stays the same, if there is one."""
    active = parse_users(lines)[0]
    out = with_active_user(lines, user)
    return with_active_user(out, active) if active and active != user else out


def only_user(lines, user):
    """hosts.yml lines where user is active and the only one signed in on github.com."""
    lines = with_active_user(lines, user)
    for other in [u for u in parse_users(lines)[1] if u != user]:
        lines = without_user(lines, other)
    return lines


def listed_elsewhere(folder):
    """The users of every folder cc-profiles manages but this one."""
    return {u for f, _ in all_folders() if os.path.realpath(f) != os.path.realpath(folder) for u in gh_users(f)[1]}


def remember(users, bk):
    """List users in the accounts folder, so that an account taken off a profile's folder is still
    one you can pick. No token is involved: they are in the keychain."""
    folder = accounts_folder()
    lines = hosts_lines(folder)
    new = [u for u in users if u not in parse_users(lines)[1]]
    if not new:
        return
    if not os.path.isdir(folder):
        bk.mkdir(folder)
        os.chmod(folder, 0o700)
    path = os.path.join(folder, "hosts.yml")
    bk.copy(path, f"hosts-{os.path.basename(folder)}.yml")
    for u in new:
        lines = with_user(lines, u)
    write_text(path, "\n".join(lines) + "\n")
    os.chmod(path, 0o600)


def restrict_folder(folder, bk):
    """Leave in a profile's folder only the account it uses, so that a session there sees no other
    account to switch to. Not a folder with a token written in it: taking a user off would delete
    the token. Returns the users taken off (kept listed in another folder)."""
    lines = hosts_lines(folder)
    active, users, insecure = parse_users(lines)
    extra = [u for u in users if u != active]
    if not active or not extra or insecure:
        return []
    remember([u for u in extra if u not in listed_elsewhere(folder)], bk)
    path = os.path.join(folder, "hosts.yml")
    bk.copy(path, f"hosts-{os.path.basename(folder)}.yml")
    write_text(path, "\n".join(only_user(lines, active)) + "\n")
    os.chmod(path, 0o600)
    return extra


def restrict(prof, bk):
    """restrict_folder() for a profile's own folder. Default's is your terminal's too: left as it is."""
    if is_default(prof) or shares_settings(prof) or not set_up(prof):
        return []
    return restrict_folder(own_folder(prof), bk)


def copy_folder(src, dst, bk):
    """A new GitHub CLI folder with src's settings and its active user alone, and no token line."""
    bk.mkdir(os.path.dirname(dst))
    bk.created(dst)  # journaled first: restoring removes the folder with what is in it
    os.mkdir(dst, 0o700)
    lines = [l for l in hosts_lines(src) if not TOKEN_LINE.match(l)]
    active, users, _ = parse_users(lines)
    if active and len(users) > 1:
        lines = only_user(lines, active)
        remember([u for u in users if u != active and u not in listed_elsewhere(dst)], bk)
    if lines:
        write_text(os.path.join(dst, "hosts.yml"), "\n".join(lines) + "\n")
        os.chmod(os.path.join(dst, "hosts.yml"), 0o600)
    if os.path.isfile(os.path.join(src, "config.yml")):
        with open(os.path.join(src, "config.yml")) as f:
            write_text(os.path.join(dst, "config.yml"), f.read())


def set_env(prof, values, bk):
    """Set (or, with None, remove) keys of the profile's env: in the file that has them, else settings.json."""
    f = settings_files(prof)
    files = {which: load_settings(f[which]) for which in ("settings", "local")}
    for which, (_, err) in files.items():
        if err:
            raise ApiError(f"{os.path.basename(f[which])} has an error ({err}): fix it in the advanced editor")
    changed = set()
    for k, v in values.items():
        holders = [w for w, (d, _) in files.items() if isinstance(d.get("env"), dict) and k in d["env"]]
        targets = holders if v is None else \
            ([w for w in holders if files[w][0]["env"][k] != v] if holders else ["settings"])
        for w in targets:
            data = files[w][0]
            env = dict(data.get("env") if isinstance(data.get("env"), dict) else {})
            if v is None:
                env.pop(k, None)
            else:
                env[k] = v
            if env:
                data["env"] = env
            else:
                data.pop("env", None)
            changed.add(w)
    for w in sorted(changed):
        save_settings_file(prof, w, files[w][0], bk)


def give_own_folder(prof, bk):
    """Create the profile's folder if it is missing (signed in as the account it uses now) and point
    GH_CONFIG_DIR to it. Returns a line saying what happened, or None when there is nothing to do."""
    if set_up(prof):
        return None
    own, now = own_folder(prof), used_folder(prof)
    if not os.path.isdir(own):
        src = now if os.path.isdir(now) else gh_default_dir()
        if not os.path.isdir(src):
            return None  # the GitHub CLI was never used here: nothing to give it yet
        copy_folder(src, own, bk)
    set_env(prof, {GH_ENV: own}, bk)
    user = gh_user(own)
    return f"{prof['label']}: {pretty(own)}" + (f", GitHub as {user}" if user else ", not signed in to GitHub")


def needs_restricting(prof):
    if is_default(prof) or shares_settings(prof) or not set_up(prof):
        return False
    active, users, insecure = gh_users(own_folder(prof))
    return bool(active) and len(users) > 1 and not insecure


def ensure_gh_folders():
    """At every start of the server: every profile gets its own GitHub CLI folder, with only the
    account it uses in it. Returns (lines to print, backup path or None)."""
    todo = [p for p in profiles() if not folder_missing(p) and (not set_up(p) or needs_restricting(p))]
    if not todo:
        return [], None
    bk, lines = Backup("github-folders", "A GitHub CLI folder for each profile"), []
    for p in todo:
        line = give_own_folder(p, bk)
        gone = restrict(p, bk)
        if gone:
            line = f"{p['label']}: only {gh_user(own_folder(p))} is left in {pretty(own_folder(p))} (taken off: {', '.join(gone)})"
        if line:
            lines.append(line)
            bk.note(line)
    return lines, bk.close()


def new_profile_folder(new, pid, bk):
    """For a profile being created: its own GitHub CLI folder, signed in as the default account.
    Returns a note for the message, or None."""
    if os.path.islink(os.path.join(new, "settings.json")):
        return "its settings.json is shared, so its GitHub account is the source profile's"
    own, src = os.path.join(HOME, ".config", f"gh-{pid}"), gh_default_dir()
    if not os.path.isdir(own):
        if not os.path.isdir(src):
            return None
        copy_folder(src, own, bk)
    settings = os.path.join(new, "settings.json")
    data = read_json(settings, {}) if os.path.exists(settings) else {}
    data = data if isinstance(data, dict) else {}
    env = data.get("env") if isinstance(data.get("env"), dict) else {}
    copied_from = env.get(GH_ENV) or gh_default_dir()  # the base's folder, when settings.json was copied
    data["env"] = dict(env, **{GH_ENV: own})
    write_json(settings, data)  # inside the new profile's folder: restoring removes it with the folder
    bk.note(f"{GH_ENV} = {pretty(own)}")
    user = gh_user(own)
    if not user or gh_users(src)[2]:  # the token stayed in the source's hosts.yml
        return f"sign in to GitHub for it with GH_CONFIG_DIR={pretty(own)} gh auth login"
    note = f"GitHub as {user}, from {pretty(own)}: pick another account in Profiles → GitHub"
    return note + new_profile_identity({"dir_abs": new, "label": pid}, user, gh_user(copied_from), bk)


def new_profile_identity(prof, user, base_user, bk):
    """A new profile commits as its GitHub account: an identity copied from a base signed in to
    another account is replaced (it would sign the new account's commits with the base's name).
    Returns a note for the message."""
    cur = current_identity(prof)
    if cur and (not base_user or base_user == user):  # same account, or unknown (an import): kept
        return ""
    sug = suggested_identity(prof, user)
    if not sug or sug == cur:
        return ""
    want = {k: sug["name"] for k in GIT_ENV["name"]}
    want.update({k: sug["email"] for k in GIT_ENV["email"]})
    set_env(prof, want, bk)
    bk.note(f"commits by {sug['name']} <{sug['email']}>")
    was = f", not {cur['name']} <{cur['email']}> copied from the base" if cur else ""
    return f"; commits by {sug['name']} <{sug['email']}>{was}: change it in Profiles → GitHub"


def git_uses_gh():
    """Whether git asks gh for github.com passwords: otherwise git push ignores GH_CONFIG_DIR."""
    git = find_tool("git")
    if not git:
        return None
    helpers = []
    for key in ("credential.https://github.com.helper", "credential.helper"):
        try:
            r = subprocess.run([git, "config", "--global", "--get-all", key], capture_output=True, text=True,
                               timeout=5, env=tool_env())
            helpers += r.stdout.split("\n")
        except (OSError, subprocess.TimeoutExpired):
            return None
    return any("gh auth git-credential" in h for h in helpers)


def github_state():
    rows = []
    for p in profiles():
        env, _ = profile_env(p)
        active, users, _ = gh_users(used_folder(p))
        rows.append({"id": p["id"], "label": p["label"], "dir": pretty(own_folder(p)), "user": active,
                     "users": users, "set_up": set_up(p), "shared": shares_settings(p), "default": is_default(p),
                     "name": env.get(GIT_ENV["name"][0], ""), "email": env.get(GIT_ENV["email"][0], ""),
                     "suggest": suggested_identity(p), "renamed": renamed_to(used_folder(p)), **profile_ssh(p)})
    return {"gh": bool(gh_binary()), "git_uses_gh": git_uses_gh(), "accounts": known_users(), "profiles": rows,
            "ssh_keys": ssh_keys(), "ssh_dir": pretty(ssh_dir()),
            "account_list": account_list(), "accounts_dir": pretty(accounts_folder())}


def op_github_remove(user):
    """Take an account off every GitHub CLI folder cc-profiles manages. Its token stays in the keychain
    (`gh auth logout` removes it): restoring the backup brings the account back as it was."""
    acc = next((a for a in account_list() if a["user"] == user), None)
    if not acc:
        raise ApiError(f"Unknown GitHub account: {user}", 404)
    if acc["used_by"]:
        raise ApiError(f"{', '.join(acc['used_by'])} {'uses' if len(acc['used_by']) == 1 else 'use'} {user}: "
                       "connect another account there first")
    if acc["insecure"]:
        raise ApiError(f"The token of {user} is written in hosts.yml: sign out in a terminal with "
                       f"gh auth logout --hostname github.com --user {user}")
    bk = Backup("github-remove", f"Remove GitHub account {user}")
    for folder, _ in all_folders():
        lines = hosts_lines(folder)
        if user not in parse_users(lines)[1]:
            continue
        path = os.path.join(folder, "hosts.yml")
        bk.copy(path, f"hosts-{os.path.basename(folder)}.yml")
        write_text(path, "\n".join(without_user(lines, user)) + "\n")
        os.chmod(path, 0o600)
        bk.note(f"{pretty(folder)}: {user} removed")
    return {"message": f"{user} removed from {plural_folders(len(acc['folders']))}. Its token is still in the "
                       f"keychain: to delete it, run gh auth logout --hostname github.com --user {user}",
            "backup": bk.close()}


def plural_folders(n):
    return f"{n} GitHub CLI folder" + ("" if n == 1 else "s")


def op_github_setup(pid):
    """Give a profile its own folder now (the server does it at every start)."""
    prof = profile(pid)
    if set_up(prof):
        return {"message": f"{prof['label']} already has its own GitHub CLI folder."}
    bk = Backup("github-folders", f"GitHub CLI folder of {prof['label']}")
    line = give_own_folder(prof, bk)
    if not line:
        bk.close()
        raise ApiError("The GitHub CLI was never used on this computer: sign in with gh auth login first")
    bk.note(line)
    return {"message": line + "." + session_hint(prof), "backup": bk.close()}


def account_change(prof, user):
    """Check that user can become the profile's account; None when it already is."""
    if shares_settings(prof):
        raise ApiError(f"{prof['label']} shares settings.json with the source profile, and so its GitHub account")
    if not set_up(prof):
        raise ApiError(f"{prof['label']} has no GitHub CLI folder of its own yet: set it up first")
    if user not in known_users():
        raise ApiError(f"{user} is not signed in to the GitHub CLI here: add the account first")
    return None if gh_user(own_folder(prof)) == user else user


# ---------------------------------------------------------------------------
# Who the commits are by
# ---------------------------------------------------------------------------
# Every profile has a commit identity. Left empty, it is filled in from the profile's GitHub
# account: the name of its public profile (or the user name) and its noreply address,
# <id>+<user>@users.noreply.github.com, which GitHub links to the account. The id comes from
# GitHub's public API, without a token; offline, the git config, or <user>@users.noreply.github.com.
GITHUB_API = os.environ.get("CC_PROFILES_GITHUB_API", "https://api.github.com")
_public = {}


def public_user(user):
    """{id, name} of a GitHub user from the public API, kept for a day (a failure for 10 minutes)."""
    hit = _public.get(user)
    if hit and time.time() - hit[0] < (86400 if hit[1] else 600):
        return hit[1]
    info = None
    try:
        req = urllib.request.Request(f"{GITHUB_API}/users/{urllib.parse.quote(user)}",
                                     headers={"Accept": "application/vnd.github+json"})
        with urllib.request.urlopen(req, timeout=5) as r:
            data = json.load(r)
        if isinstance(data, dict) and isinstance(data.get("id"), int):
            info = {"id": data["id"], "name": (data.get("name") or "").strip()}
    except (OSError, ValueError):
        pass
    _public[user] = (time.time(), info)
    return info


def git_config_identity():
    git = find_tool("git")
    out = {}
    for key in ("name", "email"):
        try:
            r = subprocess.run([git, "config", "--global", "--get", f"user.{key}"], capture_output=True, text=True,
                               timeout=5, env=tool_env()) if git else None
        except (OSError, subprocess.TimeoutExpired):
            r = None
        out[key] = r.stdout.strip() if r and r.returncode == 0 else ""
    return out if out["name"] and EMAIL.fullmatch(out["email"]) else None


_owners = {}


def token_owner(folder):
    """{id, login, name} of the account whose token gh holds for the active user of folder, asked
    through gh itself (the token stays in the keychain, cc-profiles never reads it). It differs from
    the login in hosts.yml when the account was renamed on GitHub after signing in: the old name may
    now belong to someone else. Kept while hosts.yml does not change, for a day (a failure for
    10 minutes); None without gh, offline or signed out. CC_PROFILES_GH_CHECK=0 turns it off (tests)."""
    if os.environ.get("CC_PROFILES_GH_CHECK") == "0" or not gh_user(folder):
        return None
    gh = gh_binary()
    if not gh:
        return None
    key, sig = folder, file_sig(os.path.join(folder, "hosts.yml"))
    hit = _owners.get(key)
    if hit and hit[1] == sig and time.time() - hit[0] < (86400 if hit[2] else 600):
        return hit[2]
    info = None
    try:
        r = subprocess.run([gh, "api", "user", "--hostname", "github.com"], capture_output=True, text=True,
                           timeout=8, env=dict(tool_env(), GH_CONFIG_DIR=folder, GH_PROMPT_DISABLED="1"))
        data = json.loads(r.stdout) if r.returncode == 0 else None
        if isinstance(data, dict) and isinstance(data.get("id"), int) and USER.fullmatch(str(data.get("login"))):
            info = {"id": data["id"], "login": data["login"], "name": (data.get("name") or "").strip()}
    except (OSError, subprocess.TimeoutExpired, ValueError):
        pass
    _owners[key] = (time.time(), sig, info)
    return info


def renamed_to(folder):
    """The account's current name when it was renamed on GitHub after signing in to folder, else None."""
    owner = token_owner(folder)
    return owner["login"] if owner and owner["login"] != gh_user(folder) else None


def suggested_identity(prof, user=None):
    """The commit identity of a profile's GitHub account (user: that account instead of the active one),
    or the git config without an account; None when there is neither."""
    folder = used_folder(prof)
    user = user or gh_user(folder)
    if not user:
        return git_config_identity()
    owner = token_owner(folder) if user == gh_user(folder) else None
    if owner:  # the account itself, even renamed: its old name may be someone else's now
        return {"name": owner["name"] or owner["login"], "email": f"{owner['id']}+{owner['login']}@users.noreply.github.com"}
    info = public_user(user)
    if info:
        return {"name": info["name"] or user, "email": f"{info['id']}+{user}@users.noreply.github.com"}
    return git_config_identity() or {"name": user, "email": f"{user}@users.noreply.github.com"}


def current_identity(prof):
    env, _ = profile_env(prof)
    name, email = env.get(GIT_ENV["name"][0], ""), env.get(GIT_ENV["email"][0], "")
    return {"name": name, "email": email} if name and email else None


def identity_change(prof, name, email):
    """The env values for a commit identity (both empty: the one of its account); None when nothing changes."""
    name, email = (name or "").strip(), (email or "").strip()
    if "\n" in name or "\n" in email:
        raise ApiError("Name and email must be one line each")
    if not name and not email:
        sug = suggested_identity(prof)
        if not sug:
            raise ApiError(f"{prof['label']}: write the name and email for its commits (it has no GitHub account to take them from)")
        name, email = sug["name"], sug["email"]
    if bool(name) != bool(email):
        raise ApiError(f"{prof['label']}: write both the name and the email for commits, or leave both empty to use its account's")
    if email and not EMAIL.fullmatch(email):
        raise ApiError(f"{prof['label']}: not an email address: {email}")
    want = {k: name or None for k in GIT_ENV["name"]}
    want.update({k: email or None for k in GIT_ENV["email"]})
    env, _ = profile_env(prof)
    return None if all(env.get(k) == v for k, v in want.items()) else want


# ---------------------------------------------------------------------------
# Which SSH key git uses
# ---------------------------------------------------------------------------
# git over SSH (git@github.com:…) ignores the GitHub CLI: it signs in with an SSH key. A profile
# can pick one of the keys in ~/.ssh, set as GIT_SSH_COMMAND in its env; IdentitiesOnly keeps ssh
# from offering the agent's other keys first (GitHub would take the first one it knows, maybe
# another account's). Only file names are read, never a private key, and no key is copied.
SSH_ENV = "GIT_SSH_COMMAND"


def ssh_dir():
    return os.path.join(HOME, ".ssh")


def ssh_keys():
    """The private keys in ~/.ssh (a file with a .pub next to it): [{path, comment}], the comment of its .pub."""
    try:
        names = sorted(os.listdir(ssh_dir()))
    except OSError:
        return []
    out = []
    for n in names:
        path = os.path.join(ssh_dir(), n)
        if n.endswith(".pub") or n.startswith(".") or not os.path.isfile(path) or not os.path.isfile(path + ".pub"):
            continue
        try:
            with open(path + ".pub") as f:
                parts = f.readline().split(None, 2)
        except (OSError, UnicodeDecodeError):
            parts = []
        out.append({"path": pretty(path), "comment": parts[2].strip() if len(parts) > 2 else ""})
    return out


def ssh_command(path):
    return f"ssh -i {shlex.quote(path)} -o IdentitiesOnly=yes"


def ssh_key_of(cmd):
    """The key file of a GIT_SSH_COMMAND written by cc-profiles (as ~/…), or None for any other command."""
    try:
        parts = shlex.split(cmd) if isinstance(cmd, str) else []
    except ValueError:
        return None
    if len(parts) == 5 and parts[0] == "ssh" and parts[1] == "-i" and parts[3:] == ["-o", "IdentitiesOnly=yes"]:
        return pretty(os.path.expanduser(parts[2]))
    return None


def profile_ssh(prof):
    """{ssh: the key picked (~/…) or "", ssh_custom: a GIT_SSH_COMMAND written by hand, ssh_missing}."""
    cmd = profile_env(prof)[0].get(SSH_ENV)
    if not cmd:
        return {"ssh": "", "ssh_custom": "", "ssh_missing": False}
    key = ssh_key_of(cmd)
    if not key:
        return {"ssh": "", "ssh_custom": str(cmd), "ssh_missing": False}
    return {"ssh": key, "ssh_custom": "", "ssh_missing": not os.path.isfile(os.path.expanduser(key))}


def ssh_change(prof, key):
    """The env value for the profile's SSH key ("" for none); False when nothing changes."""
    key = (key or "").strip()
    if key and key not in {k["path"] for k in ssh_keys()}:
        raise ApiError(f"Not an SSH key in {pretty(ssh_dir())}: {key}. Create one with ssh-keygen -t ed25519 first")
    cur = profile_env(prof)[0].get(SSH_ENV)
    want = ssh_command(os.path.expanduser(key)) if key else None
    if not key and not cur:
        return False
    if key and ssh_key_of(cur) == key:
        return False
    return want


def apply_ssh(prof, want, bk):
    set_env(prof, {SSH_ENV: want}, bk)
    key = ssh_key_of(want) if want else None
    note = f"git over SSH in {prof['label']} uses {key}" if key else f"git over SSH in {prof['label']} uses the default keys"
    bk.note(note)
    return note + shared_note(settings_files(prof)["settings"])


def apply_account(prof, user, bk):
    folder = own_folder(prof)
    path = os.path.join(folder, "hosts.yml")
    bk.copy(path, f"hosts-{os.path.basename(folder)}.yml")
    write_text(path, "\n".join(with_active_user(hosts_lines(folder), user)) + "\n")
    os.chmod(path, 0o600)
    restrict(prof, bk)  # the account it used until now leaves the folder
    bk.note(f"{prof['label']}: GitHub as {user} ({pretty(folder)})")
    return f"{prof['label']} uses GitHub as {user}" + (" (your terminal too)" if is_default(prof) else "")


def apply_identity(prof, want, bk):
    set_env(prof, want, bk)
    name, email = want[GIT_ENV["name"][0]], want[GIT_ENV["email"][0]]
    bk.note(f"{prof['label']}: commits by {name} <{email}>")
    return f"commits in {prof['label']} are by {name} <{email}>" + shared_note(settings_files(prof)["settings"])


def op_github_save(changes):
    """Save the GitHub table: every change is checked first, then all are written in one backup.
    changes: [{"profile", "user"?, "name"?, "email"?, "ssh"?}]."""
    if not isinstance(changes, list) or not changes:
        raise ApiError("Nothing to save")
    plan = []
    for c in changes:
        if not isinstance(c, dict):
            raise ApiError("Invalid change")
        prof = profile(c.get("profile"))
        user = account_change(prof, c["user"]) if c.get("user") else None
        want = identity_change(prof, c.get("name"), c.get("email")) if "name" in c or "email" in c else None
        if user and not want:
            want = follow_account(prof, user)
        ssh = ssh_change(prof, c.get("ssh")) if "ssh" in c else False
        if user or want or ssh is not False:
            plan.append((prof, user, want, ssh))
    if not plan:
        return {"message": "Nothing changed."}
    bk = Backup("github", "GitHub settings of " + ", ".join(p["label"] for p, _, _, _ in plan))
    notes = []
    for prof, user, want, ssh in plan:
        if user:
            notes.append(apply_account(prof, user, bk))
        if want:
            notes.append(apply_identity(prof, want, bk))
        if ssh is not False:
            notes.append(apply_ssh(prof, ssh, bk))
    msg = "; ".join(notes)
    profs = [p for p, _, _, _ in plan]
    hint = session_hint(profs[0]) if len(profs) == 1 else " Open Claude Code sessions pick it up when they restart."
    return {"message": msg[0].upper() + msg[1:] + "." + hint, "backup": bk.close()}


def follow_account(prof, user):
    """The env values that move a commit identity taken from the profile's account to user's, or None
    when the identity was written by hand (or is missing: identity_change() fills that in)."""
    cur = current_identity(prof)
    if not cur or cur != suggested_identity(prof):
        return None
    new = suggested_identity(prof, user)
    return identity_change(prof, new["name"], new["email"]) if new and new != cur else None


def op_github_account(pid, user):
    """Make user the active GitHub account of the profile's own folder."""
    prof = profile(pid)
    if not account_change(prof, user):
        return {"message": f"{prof['label']} already uses GitHub as {user}."}
    want = follow_account(prof, user)
    bk = Backup("github", f"GitHub account of {prof['label']}: {user}")
    msg = apply_account(prof, user, bk)
    if want:
        msg += "; " + apply_identity(prof, want, bk)
    return {"message": msg + "." + session_hint(prof), "backup": bk.close()}


def ensure_identities():
    """At every start of the server: a profile without a commit identity gets the one of its
    account. Returns (lines to print, backup path or None)."""
    todo = []
    for p in profiles():
        if folder_missing(p) or shares_settings(p) or current_identity(p):
            continue
        sug = suggested_identity(p)
        if sug:
            todo.append((p, identity_change(p, sug["name"], sug["email"])))
    todo = [(p, want) for p, want in todo if want]
    if not todo:
        return [], None
    bk = Backup("github-identity", "Commit identity of " + ", ".join(p["label"] for p, _ in todo))
    lines = [apply_identity(p, want, bk) for p, want in todo]
    return lines, bk.close()


def op_github_identity(pid, name, email):
    """Who the commits made in a profile are by: GIT_AUTHOR_* and GIT_COMMITTER_* in its env."""
    prof = profile(pid)
    want = identity_change(prof, name, email)
    if not want:
        return {"message": f"The commits of {prof['label']} already use these settings."}
    bk = Backup("github", f"Commit identity of {prof['label']}")
    msg = apply_identity(prof, want, bk)
    return {"message": msg[0].upper() + msg[1:] + "." + session_hint(prof), "backup": bk.close()}
