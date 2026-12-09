"""Remote machines: a command that starts Claude Code on another computer through ssh.

A fake ssh records its arguments, so the tests check what would run on the other computer
without reaching one; the end of each test restores every backup and compares the fake home.
"""
import json
import os
import shutil
import subprocess

from helpers import basic_home

import pytest

from cc_profiles import remotes
from cc_profiles.remotes import CHECK, CHECK_DONE, remote_command, remote_shell

NAME = "Sam's MacBook Pro.local"  # CC_PROFILES_COMPUTER_NAME of the test servers
SESSION = "claude-sam-s-macbook-pro"

FAKE_SSH = """#!/bin/sh
# a fake ssh: records its arguments; host "down" fails like a refused key, the others have claude
printf '%s\\n' "$@" > "$(dirname "$0")/ssh-args"
case " $* " in
  *cc-profiles-images*) echo "Welcome"; echo "/home/me/.cache/cc-profiles-images"; exit 0 ;;
  *"@down "*) echo "me@down: Permission denied (publickey)." >&2; exit 255 ;;
  *" broken "*) echo "Welcome"; echo "fish: Unsupported use of '='." >&2; exit 1 ;;
esac
echo "Welcome"
echo "/home/me/.local/bin/claude"
echo "tmux: missing"
echo "cc-profiles: checked"
"""


def fake_ssh(home):
    p = home.path("bin/ssh")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(FAKE_SSH)
    p.chmod(0o755)
    return p


def test_a_remote_machine_gets_a_command(home, app_factory):
    basic_home(home)
    home.write(".ssh/config", "Host *\n    AddKeysToAgent yes\nInclude conf.d/*\nHost station gpu-?\n    HostName 10.0.0.2\n")
    home.write(".ssh/conf.d/work", "Host build # the build server\n")
    home.path("Applications/iTerm.app").mkdir(parents=True)  # a terminal on Linux runners too (dry run)
    ssh = fake_ssh(home)
    before = home.snapshot()
    app = app_factory(CC_PROFILES_SSH_BINARY=str(ssh), CC_PROFILES_TERMINAL_DRYRUN="1", CC_PROFILES_TERMINAL_PLATFORM="darwin",
                      CC_PROFILES_COMPUTER_NAME=NAME)

    st = app.get("/api/remotes")
    assert st["remotes"] == [] and st["hosts"] == ["build", "station"] and st["ssh"]

    # never an option for ssh, never a command already taken
    assert "Write a host" in app.post_error("/api/remotes/add", {"label": "X", "host": "-oProxyCommand=sh", "command": "claude-x"})
    assert "Write a host" in app.post_error("/api/remotes/add", {"label": "X", "host": "a b", "command": "claude-x"})
    assert "already used" in app.post_error("/api/remotes/add", {"label": "X", "host": "station", "command": "claude-work"})
    assert "line breaks" in app.post_error("/api/remotes/add", {"label": "X\nY", "host": "station", "command": "claude-x"})

    r = app.post("/api/remotes/add", {"label": "Station", "host": "station", "command": "claude-station"})
    assert r["message"].startswith("Added Station: run claude-station") and r["id"] == "claude-station"
    launcher = home.path(".local/bin/claude-station")
    assert os.access(launcher, os.X_OK) and "# managed by cc-profiles (remote: Station)" in launcher.read_text()
    cfg = json.loads(home.path(".cc-profiles/config.json").read_text())
    assert cfg["remotes"] == [{"id": "claude-station", "label": "Station", "host": "station", "command": "claude-station"}]
    row = app.get("/api/remotes")["remotes"][0]
    assert row["launcher_ok"] and row["launcher"] == "~/.local/bin/claude-station" and row["session"] == SESSION
    assert "already used" in app.post_error("/api/remotes/add", {"label": "Y", "host": "build", "command": "claude-station"})
    # a new profile cannot take the command either
    assert "already used" in app.post_error("/api/profiles/create", {"label": "Station", "id": "station", "base": ""})

    # the launcher runs ssh with a terminal, the host after --, and on the other side a login
    # shell that starts claude (in tmux when there is one)
    env = dict(os.environ, PATH=f"{ssh.parent}:/usr/bin:/bin")
    subprocess.run([str(launcher)], env=env, check=True, timeout=10, capture_output=True)
    args = home.path("bin/ssh-args").read_text().splitlines()
    assert args[:5] == ["-o", "ConnectTimeout=10", "-t", "--", "station"] and len(args) == 6
    args = args[2:]  # the rest as before: -t, --, the host, the command
    remote_bin = home.path("remote-bin")
    remote_bin.mkdir()
    (remote_bin / "claude").write_text("#!/bin/sh\necho claude-started\n")
    (remote_bin / "claude").chmod(0o755)
    # only remote_bin on the PATH: CI runners have a real tmux in /usr/bin
    out = subprocess.run(["/bin/sh", "-c", args[3]], capture_output=True, text=True, timeout=10,
                         env={"SHELL": "/bin/sh", "PATH": str(remote_bin), "HOME": str(home.path("remote-home"))})
    assert "claude-started" in out.stdout, out.stderr  # no tmux in that PATH: claude alone
    (remote_bin / "tmux").write_text('#!/bin/sh\necho "tmux $*"\n')
    (remote_bin / "tmux").chmod(0o755)
    out = subprocess.run(["/bin/sh", "-c", args[3]], capture_output=True, text=True, timeout=10,
                         env={"SHELL": "/bin/sh", "PATH": str(remote_bin), "HOME": str(home.path("remote-home"))})
    # back into the same session next time: this computer's own, so two computers work side by side
    assert f"tmux new-session -A -s {SESSION} claude" in out.stdout
    # with no session of its own yet, it takes the one every computer shared before 0.9.3, unless someone is in it
    assert f"tmux has-session -t ={SESSION}" in out.stdout and "if-shell" not in out.stdout
    (remote_bin / "tmux").write_text('#!/bin/sh\necho "tmux $*"\n[ "$1" != has-session ]\n')
    out = subprocess.run(["/bin/sh", "-c", args[3]], capture_output=True, text=True, timeout=10,
                         env={"SHELL": "/bin/sh", "PATH": str(remote_bin), "HOME": str(home.path("remote-home"))})
    assert f"tmux if-shell -F -t =claude #{{session_attached}}  rename-session -t =claude {SESSION}" in out.stdout
    assert f"tmux new-session -A -s {SESSION} claude" in out.stdout
    shutil.rmtree(remote_bin)
    shutil.rmtree(home.path("remote-home"), ignore_errors=True)

    # Open in terminal: a script that runs the same ssh, then leaves a shell open
    r = app.post("/api/remotes/open", {"id": "claude-station"})
    assert r["message"].startswith("Opening Station in ") and r["message"].endswith(": Claude Code on station.")
    text = open(r["script"]).read()
    assert "ssh -o ConnectTimeout=10 -t -- station " in text and text.endswith('exec "${SHELL:-/bin/sh}" -l\n')

    # Check: ssh without a prompt, then where claude and tmux are
    c = app.get("/api/remotes/check?id=claude-station")
    assert c == {"ok": True, "reach": True, "claude": "/home/me/.local/bin/claude", "tmux": None}
    args = home.path("bin/ssh-args").read_text().splitlines()
    assert args[:6] == ["-o", "BatchMode=yes", "-o", "ConnectTimeout=8", "--", "station"]

    # a login shell there that stops before the end of the check (an unknown syntax): never "ok"
    app.post("/api/remotes/add", {"label": "Broken", "host": "broken", "command": "claude-broken"})
    c = app.get("/api/remotes/check?id=claude-broken")
    assert c == {"ok": False, "reach": True, "error": "The login shell on broken could not run the check: fish: Unsupported use of '='."}
    app.post("/api/remotes/delete", {"id": "claude-broken"})

    app.post("/api/remotes/add", {"label": "Down", "host": "me@down", "command": "claude-down"})
    c = app.get("/api/remotes/check?id=claude-down")
    assert not c["reach"] and "Permission denied" in c["error"] and "ssh-copy-id" in c["hint"]
    # the command says in words what went wrong, and where to look
    out = subprocess.run([str(home.path(".local/bin/claude-down"))], env=env, capture_output=True, text=True, timeout=10)
    assert out.returncode == 255
    assert "Could not reach me@down. In cc-profiles, Profiles → Remote machines → Down → Check says what is wrong." in out.stderr
    tool(ssh.parent, "ssh-127", "exit 127\n")
    lines = home.path(".local/bin/claude-down").read_text().replace("ssh -o", "ssh-127 -o")
    gone = subprocess.run(["/bin/sh", "-c", lines], env=env, capture_output=True, text=True, timeout=10)
    assert gone.returncode == 127 and "Claude Code was not found on me@down" in gone.stderr
    home.path("bin/ssh-127").unlink()

    r = app.post("/api/remotes/delete", {"id": "claude-down"})
    assert "Nothing changed on me@down" in r["message"] and not home.path(".local/bin/claude-down").exists()
    assert [x["id"] for x in app.get("/api/remotes")["remotes"]] == ["claude-station"]

    home.path("bin/ssh-args").unlink()
    app.restore_all()
    assert home.snapshot() == before


def tool(folder, name, text):
    p = folder / name
    p.write_text("#!/bin/sh\n" + text)
    p.chmod(0o755)


def test_paste_sends_images_to_the_remote_machine(home, app_factory):
    """<command>-paste: the files given, or the clipboard's image, go to the remote computer with scp,
    and their paths there go to the clipboard."""
    basic_home(home)
    ssh = fake_ssh(home)
    bin_ = ssh.parent
    tool(bin_, "scp", 'printf "%s\\n" "$@" > "$(dirname "$0")/scp-args"\n')
    tool(bin_, "pbcopy", 'cat > "$(dirname "$0")/clipboard"\n')
    tool(bin_, "pngpaste", 'printf PNG > "$1"\n')
    before = home.snapshot()
    app = app_factory(CC_PROFILES_SSH_BINARY=str(ssh))
    r = app.post("/api/remotes/add", {"label": "Station", "host": "station", "command": "claude-station"})
    assert "claude-station-paste to send it the image" in r["message"]
    paste = home.path(".local/bin/claude-station-paste")
    assert os.access(paste, os.X_OK) and "# managed by cc-profiles (remote: Station, paste)" in paste.read_text()
    assert app.get("/api/remotes")["remotes"][0]["paste"] == "claude-station-paste"
    # the paste command is taken too, by a profile or another remote machine
    assert "already used" in app.post_error("/api/remotes/add", {"label": "P", "host": "station", "command": "claude-station-paste"})

    env = dict(os.environ, PATH=f"{bin_}:/usr/bin:/bin")
    shot = home.path("Desktop/my shot.png")
    shot.parent.mkdir(exist_ok=True)
    shot.write_bytes(b"PNG")
    out = subprocess.run([str(paste), str(shot)], env=env, capture_output=True, text=True, timeout=10)
    assert out.returncode == 0, out.stderr
    path = out.stdout.strip()
    assert path.startswith("/home/me/.cache/cc-profiles-images/") and path.endswith("-1-my_shot.png")
    assert home.path("bin/clipboard").read_text() == path
    scp = home.path("bin/scp-args").read_text().splitlines()
    assert scp[:4] == ["-q", "-o", "ConnectTimeout=10", "--"] and scp[4].endswith("-1-my_shot.png")
    assert scp[5] == "station:/home/me/.cache/cc-profiles-images/"

    out = subprocess.run([str(paste)], env=env, capture_output=True, text=True, timeout=10)  # the clipboard's image
    assert out.returncode == 0 and "/clipboard-" in out.stdout and out.stdout.strip().endswith(".png")

    tool(bin_, "pngpaste", "exit 1\n")  # nothing in the clipboard
    out = subprocess.run([str(paste)], env=env, capture_output=True, text=True, timeout=10)
    assert out.returncode == 1 and "No image in the clipboard" in out.stderr
    out = subprocess.run([str(paste), "missing.png"], env=env, capture_output=True, text=True, timeout=10)
    assert out.returncode == 1 and "Not a file: missing.png" in out.stderr

    app.post("/api/remotes/delete", {"id": "claude-station"})
    assert not paste.exists() and not home.path(".local/bin/claude-station").exists()
    shutil.rmtree(home.path("Desktop"))
    for f in ("scp-args", "clipboard", "ssh-args"):
        home.path(f"bin/{f}").unlink()
    tool(bin_, "pngpaste", 'printf PNG > "$1"\n')
    app.restore_all()
    assert home.snapshot() == before


def test_a_command_that_is_not_ours_is_never_replaced(home, app_factory):
    basic_home(home)
    home.write(".local/bin/claude-box", "#!/bin/sh\necho mine\n")
    home.path(".local/bin/claude-box").chmod(0o755)
    app = app_factory(CC_PROFILES_SSH_BINARY=str(fake_ssh(home)))
    err = app.post_error("/api/remotes/add", {"label": "Box", "host": "box", "command": "claude-box"})
    assert "already exists" in err
    assert home.path(".local/bin/claude-box").read_text() == "#!/bin/sh\necho mine\n"
    assert "remotes" not in json.loads(home.path(".cc-profiles/config.json").read_text())


def test_the_commands_follow_the_current_script_at_start(home, app_factory):
    """A remote command written by an older version (one tmux session for every computer) is
    rewritten when the server starts; one that is not ours, or already current, is left alone."""
    basic_home(home)
    ssh = fake_ssh(home)
    before = home.snapshot()
    env = dict(CC_PROFILES_SSH_BINARY=str(ssh), CC_PROFILES_COMPUTER_NAME=NAME)
    app = app_factory(**env)
    app.post("/api/remotes/add", {"label": "Station", "host": "station", "command": "claude-station"})
    app.post("/api/remotes/add", {"label": "Box", "host": "box", "command": "claude-boxed"})
    home.path(".local/bin/claude-boxed").write_text("#!/bin/sh\necho mine too\n")
    launcher, paste = home.path(".local/bin/claude-station"), home.path(".local/bin/claude-station-paste")
    current, current_paste = launcher.read_text(), paste.read_text()
    assert f"-s {SESSION} claude" in current
    launcher.write_text(current.replace(SESSION, "claude"))  # as 0.9.2 wrote it
    app.stop()

    app = app_factory(**env)
    assert launcher.read_text() == current and paste.read_text() == current_paste
    assert home.path(".local/bin/claude-boxed").read_text() == "#!/bin/sh\necho mine too\n"
    assert app.get("/api/backups")[0]["title"] == "Update the remote machines' commands"
    app.stop()
    app = app_factory(**env)  # nothing to do: no new backup
    assert app.get("/api/backups")[0]["title"] == "Update the remote machines' commands"
    assert len(app.get("/api/backups")) == 3
    app.post("/api/remotes/delete", {"id": "claude-boxed"})  # leaves the file that is not ours
    assert home.path(".local/bin/claude-boxed").exists()
    home.path(".local/bin/claude-boxed").unlink()
    app.restore_all()
    assert home.snapshot() == before


@pytest.mark.parametrize("name, session", [
    ("Sam's MacBook Pro.local", "claude-sam-s-macbook-pro"), ("Host-006.homenet.example.it", "claude-host-006"),
    ("build_01", "claude-build_01"), ("..", "claude"), ("", "claude"), ("ü" * 3 + "x", "claude-x"),
    ("a" * 39 + "-b", "claude-" + "a" * 39)])
def test_the_session_is_named_after_this_computer(monkeypatch, name, session):
    """Letters, digits, - and _ only (tmux refuses . and :, and the name goes into a shell line), no domain,
    at most 40 characters; nothing left, the old shared name."""
    monkeypatch.setattr(remotes, "_name", {"name": name or "."})
    assert remotes.session_name() == session


def test_on_a_mac_the_name_is_the_one_of_sharing(monkeypatch):
    """gethostname() on a Mac is often the network's (Host-006.homenet…): the session would change with it."""
    monkeypatch.setattr(remotes, "_name", {})
    monkeypatch.delenv("CC_PROFILES_COMPUTER_NAME", raising=False)
    if os.uname().sysname != "Darwin":
        pytest.skip("scutil is macOS only")
    want = subprocess.run(["scutil", "--get", "LocalHostName"], capture_output=True, text=True).stdout.strip()
    assert want and remotes.computer_name() == want


SHELLS = [s for s in ("sh", "bash", "zsh", "fish") if shutil.which(s)]


@pytest.mark.parametrize("shell", SHELLS)
def test_the_remote_lines_run_in_every_login_shell(tmp_path, shell):
    """What ssh runs goes through the user's login shell there: the same lines in sh, bash, zsh and fish."""
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    for name, text in (("claude", "echo claude-started\n"), ("tmux", 'echo "tmux $*"\n[ "$1" != has-session ]\n')):
        tool(bin_, name, text)
    login = shutil.which(shell)
    (tmp_path / ".config/fish").mkdir(parents=True)

    def profile(path):
        """The user's PATH comes from their profile files, read after the system's (which may reset it)."""
        for f in (".profile", ".bash_profile", ".zprofile", ".zshrc"):
            (tmp_path / f).write_text(f'PATH="{path}"; export PATH\n')
        (tmp_path / ".config/fish/config.fish").write_text(f"set -gx PATH {path.replace(':', ' ')}\n")

    profile(f"{bin_}:/usr/bin:/bin")
    env = {"SHELL": login, "PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "TERM": "dumb"}
    run = lambda line: subprocess.run([login, "-c", remote_command(line)], capture_output=True, text=True,
                                      timeout=20, env=env, stdin=subprocess.DEVNULL)
    out = run(remote_shell(SESSION))
    assert f"tmux new-session -A -s {SESSION} claude" in out.stdout, out.stdout + out.stderr
    assert f"rename-session -t =claude {SESSION}" in out.stdout
    out = run(CHECK)
    assert CHECK_DONE in out.stdout and str(bin_ / "claude") in out.stdout, out.stderr
    (bin_ / "tmux").unlink()  # no tmux: claude alone (a runner may have a real one in /usr/bin)
    profile(str(bin_))
    out = run(remote_shell(SESSION))
    assert "claude-started" in out.stdout and "tmux" not in out.stdout, out.stderr


@pytest.mark.skipif(not shutil.which("tmux"), reason="needs tmux")
def test_a_real_tmux_takes_the_old_session_only_once(tmp_path):
    """With a real tmux (its own socket): the session every computer shared becomes this computer's,
    and a session of its own is never replaced by it."""
    real = shutil.which("tmux")
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    tool(bin_, "tmux", f'[ "$1" = new-session ] && {{ echo "new $*"; exit 0; }}\nexec {real} "$@"\n')  # no terminal here
    tool(bin_, "claude", "sleep 60\n")
    env = {"PATH": f"{bin_}:/usr/bin:/bin", "HOME": str(tmp_path), "TMUX_TMPDIR": str(tmp_path), "TERM": "xterm"}
    tmux = lambda *a: subprocess.run([real, *a], capture_output=True, text=True, timeout=10, env=env)
    ls = lambda: sorted(tmux("list-sessions", "-F", "#{session_name}").stdout.split())
    try:
        tmux("new-session", "-d", "-s", "claude", "sleep 60")
        line = remote_shell(SESSION)
        subprocess.run(["/bin/sh", "-c", line], check=True, timeout=10, env=env, capture_output=True)
        assert ls() == [SESSION]
        tmux("new-session", "-d", "-s", "claude", "sleep 60")  # another computer, still on 0.9.2
        out = subprocess.run(["/bin/sh", "-c", line], check=True, timeout=10, env=env, capture_output=True, text=True)
        assert ls() == ["claude", SESSION] and f"new new-session -A -s {SESSION} claude" in out.stdout
    finally:
        tmux("kill-server")
