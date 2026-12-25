# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Andrea Iannarone
"""cc-profiles: the console script.

`which` and `shell-init` run on every `claude` launch once the shell function is
installed, so they skip loading the server (see byfolder.py). Everything else goes
to cli.main. `route` and `route-hook` skip it too: Claude Code waits for the hook every time it
starts a subagent (see routehook.py). `local` and `local-session` run Claude Code on a local model
(see localrun.py).
"""

import sys

FAST = ("which", "shell-init")
ROUTE = ("route", "route-hook")
LOCAL = ("local", "local-session")


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv[:1] and argv[0] in FAST:
        from .byfolder import main as fast
        sys.exit(fast(argv))
    if argv[:1] and argv[0] in ROUTE:
        from .routehook import main as route
        sys.exit(route(argv))
    if argv[:1] and argv[0] in LOCAL:
        from .localrun import main as local
        sys.exit(local(argv))
    from .cli import main as full
    return full(argv)
