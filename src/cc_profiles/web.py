# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Andrea Iannarone
"""cc-profiles: HTTP."""

import json
import os
import secrets
import shutil
import socketserver
import struct
import sys
import tempfile
import zlib
from http.server import BaseHTTPRequestHandler
from http.server import ThreadingHTTPServer
from urllib.parse import parse_qs
from urllib.parse import urlparse

from . import __version__
from . import core
from . import mascot
from .core import ApiError, STATIC_DIR, TOKEN, _lock, abort_open_backups, check_profile_folders
from .projects import (list_projects, merge_plan, move_plan, op_delete, op_merge, op_move, op_project_share, op_relink,
                       op_rule, project_share_plan)
from .memories import (
    memory_list,
    memory_projects,
    memory_read,
    memory_share_plan,
    op_memory_delete,
    op_memory_index_fix,
    op_memory_move,
    op_memory_save,
    op_memory_share,
)
from .sharing import everything_plan, list_sharing, op_share, op_share_everything, share_plan
from .settings import (
    get_settings,
    op_claude_md,
    op_global,
    op_permission_all,
    op_permissions,
    op_setting,
    op_setting_all,
    op_settings_many,
    op_settings_raw,
    permission_all_plan,
    setting_all_plan,
)
from .statusline import get_statusline, op_statusline, op_statusline_all, op_statusline_copy, statusline_all_plan, statusline_preview
from .localmodels import local_check, local_state, op_local_remove, op_local_save
from .smartrouting import op_routing_clear, op_routing_inherit, op_routing_reset, op_routing_save, routing_state, routing_try
from .routingstats import routing_stats
from .health import candidates, health
from .backups import (backup_auto, backup_changes, backup_title, list_backups, op_backup_auto, op_backup_delete, op_backup_keep,
                      op_backup_prune, op_restore)
from .info import about
from .folders import list_folders, pick_folder
from .agents import (agent_all_plan, agent_read, list_agents, op_agent_copy, op_agent_copy_all, op_agent_delete,
                     op_agent_save, op_agent_save_raw)
from .hooks import hook_all_plan, list_hooks, op_hook_copy, op_hook_copy_all, op_hook_delete, op_hook_save
from .slashcommands import (command_copy_plan, command_read, list_commands, op_command_copy, op_command_copy_all,
                            op_command_delete, op_command_save)
from .keybindings import (get_keybindings, keybindings_all_plan, op_keybindings_copy, op_keybindings_copy_all,
                          op_keybindings_delete, op_keybindings_save)
from .storage import get_storage, op_storage_clean
from .remotes import op_remote_add, op_remote_check, op_remote_delete, op_remote_open, remotes_state
from .github import (github_state, op_github_account, op_github_identity, op_github_remove, op_github_save,
                     op_github_setup)
from .extensions import (
    browser_status,
    chrome_off_all_plan,
    connectors_check,
    list_connectors,
    list_mcp,
    list_skills,
    op_skill_state,
    local_browser_all_plan,
    mcp_all_plan,
    mcp_server,
    op_chrome_off,
    op_chrome_off_all,
    op_connector,
    op_connector_forget,
    op_connectors_all,
    op_connectors_sync,
    op_local_browser,
    op_local_browser_all,
    op_mcp_copy,
    op_mcp_copy_all,
    op_mcp_delete,
    op_mcp_save,
    op_skill_copy,
    op_skill_copy_all,
    op_skill_create,
    op_skill_delete,
    op_skill_save,
    skill_all_plan,
    skill_read,
)
from .conversations import (
    conversation_projects,
    conversation_view,
    list_conversations,
    op_conversation_delete,
    op_conversation_move,
)
from .usage import usage, usage_csv
from .quota import list_accounts, op_quota_prefs, quota, quota_history, quota_prefs, quota_switch
from .search import compare, search
from .newprofile import op_create_profile
from .transfer import IMPORT_MAX, export_profile, op_import_profile
from .autoexport import export_status, op_auto_export, op_restore_export, op_run_export, profiles_with_exports
from .templates import list_templates, op_create_from_template, op_template_delete, op_template_save
from .plugins import list_plugins, op_plugin_copy, op_plugin_enable
from .editprofile import delete_plan, op_delete_profile, op_rename_folder, op_update_profile, rename_folder_plan
from .installer import claude_status, op_install
from .launchers import op_shell, shell_state, shell_which
from . import linuxapp
from .macapp import app_status, op_install_app
from .terminal import continue_plan, op_conversation_continue, op_open_terminal, op_set_terminal, terminal_status
from .updater import check_update, op_update, op_update_check, unexpected_error, update_status, whats_new

# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------
HOOK_AT = ("file", "event", "group", "index", "fp")  # how the page names a hook in a GET
STATIC_TYPES = {".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8"}


def static_file(name):
    """(bytes, content type) of the page's stylesheet or one of its scripts: only plain names
    of .css and .js files in static/, so nothing else can be read."""
    # the name read from the folder, never the one from the request
    found = [n for n in os.listdir(STATIC_DIR) if n == name and os.path.splitext(n)[1] in STATIC_TYPES]
    if not found or not os.path.isfile(os.path.join(STATIC_DIR, found[0])):
        raise ApiError("Not found", 404)
    with open(os.path.join(STATIC_DIR, found[0]), "rb") as f:
        return f.read(), STATIC_TYPES[os.path.splitext(found[0])[1]]


class Server(ThreadingHTTPServer):
    # The page asks for many things at once; macOS resets connections beyond the listen
    # queue (5 by default), which a busy machine reaches.
    request_queue_size = 64

    def server_bind(self):
        # HTTPServer.server_bind also calls socket.getfqdn(), a reverse DNS lookup
        # that can take 30 s on some Macs. The name is never used: skip it.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


# ---------------------------------------------------------------------------
# Favicon as PNG and ICO. The page links an inline SVG, which Safari ignores: it
# wants a PNG or /favicon.ico. Drawn here from mascot.py, as docs/assets/favicon.svg,
# so the repo holds no binary copy that could drift.
# ---------------------------------------------------------------------------
MASCOT = mascot.favicon_grid()
MASCOT_COLORS = {"#": mascot.rgb(mascot.FRONT) + (255,), "o": mascot.rgb(mascot.EYE) + (255,)}


def mascot_png(scale, background=None):
    """The mascot as a PNG, each pixel of the grid a scale×scale square."""
    clear = background + (255,) if background else (0, 0, 0, 0)
    rows = []
    for line in MASCOT:
        row = b"".join(bytes(MASCOT_COLORS.get(c, clear)) * scale for c in line)
        rows += [b"\0" + row] * scale
    side = len(MASCOT) * scale

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", side, side, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"".join(rows), 9)) + chunk(b"IEND", b""))


def mascot_ico(scale):
    """A one-image .ico holding the PNG, which every current browser reads."""
    png, side = mascot_png(scale), len(MASCOT) * scale
    return (struct.pack("<HHH", 0, 1, 1) + struct.pack("<BBBBHHII", side % 256, side % 256, 0, 0, 1, 32, len(png), 22) + png)


ICONS = {
    "/favicon.ico": lambda: (mascot_ico(4), "image/x-icon"),                                  # 48px
    "/favicon.png": lambda: (mascot_png(8), "image/png"),                                     # 96px
    "/apple-touch-icon.png": lambda: (mascot_png(15, (0xf5, 0xf3, 0xef)), "image/png"),       # 180px, opaque
}


class Handler(BaseHTTPRequestHandler):
    server_version = f"cc-profiles/{__version__}"

    def end_headers(self):
        # which process answers: `cc-profiles stop` and `restart` stop exactly this one
        self.send_header("X-CC-Profiles-Pid", str(os.getpid()))
        super().end_headers()

    def log_message(self, fmt, *args):
        if os.environ.get("CC_PROFILES_QUIET"):
            return
        sys.stderr.write("  " + (fmt % args) + "\n")

    # The page may run only its own scripts (static/*.js, and the two inline ones carrying
    # this response's nonce) and talk only to this server: an escaping mistake cannot run
    # injected code, load code from elsewhere or send data out. Inline styles stay allowed:
    # the page builds style="" attributes.
    CSP = ("default-src 'none'; script-src 'self' 'nonce-{nonce}'; style-src 'self' 'unsafe-inline'; "
           "img-src 'self' data:; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")

    def _send(self, status, body, ctype="application/json; charset=utf-8", nonce=""):
        data = body if isinstance(body, bytes) else body.encode()
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        if ctype.startswith("text/html"):
            self.send_header("Content-Security-Policy", self.CSP.format(nonce=nonce))
            self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(data)

    def _json(self, status, obj):
        self._send(status, json.dumps(obj, ensure_ascii=False))

    def _send_download(self, data, name, ctype):
        """Send bytes made in memory as a download."""
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Content-Disposition", f'attachment; filename="{name}"')
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def _send_file(self, path, name, ctype):
        """Stream a file as a download, then delete it (a temporary export)."""
        try:
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(os.path.getsize(path)))
            self.send_header("Content-Disposition", f'attachment; filename="{name}"')
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            with open(path, "rb") as f:
                shutil.copyfileobj(f, self.wfile, 1024 * 1024)
        finally:
            os.unlink(path)

    def _import(self, q):
        """POST /api/profiles/import: the request body is the zip itself, not JSON."""
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0:
            raise ApiError("Pick the .zip of an exported profile")
        if n > IMPORT_MAX:
            raise ApiError("The file is too big (over 2 GB)")
        fd, tmp = tempfile.mkstemp(prefix="cc-profiles-import-", suffix=".zip")
        try:
            with os.fdopen(fd, "wb") as f:
                left = n
                while left:
                    chunk = self.rfile.read(min(left, 1024 * 1024))
                    if not chunk:
                        raise ApiError("The upload was interrupted")
                    f.write(chunk)
                    left -= len(chunk)
            with _lock:
                return op_import_profile(tmp, q.get("label", ""), q.get("id", ""))
        finally:
            os.unlink(tmp)

    def _guard(self):
        # A fixed Host blocks DNS rebinding; the token blocks requests from other sites.
        if self.headers.get("Host") not in core.ALLOWED_HOSTS:
            self._json(403, {"error": "Host not allowed"})
            return False
        if self.path.startswith("/api/") and self.headers.get("X-Token") != TOKEN:
            self._json(403, {"error": "Missing or wrong token"})
            return False
        return True

    def do_GET(self):
        if not self._guard():
            return
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            if u.path in ("/", "/index.html"):
                nonce = secrets.token_urlsafe(16)
                html = open(os.path.join(STATIC_DIR, "index.html")).read()
                html = html.replace("__TOKEN__", TOKEN).replace("__NONCE__", nonce)
                return self._send(200, html, "text/html; charset=utf-8", nonce)
            if u.path.startswith("/static/"):
                return self._send(200, *static_file(u.path[len("/static/"):]))
            if u.path in ICONS:
                return self._send(200, *ICONS[u.path]())
            if u.path == "/api/profiles/export":
                path, name = export_profile(q["id"], q.get("projects") == "1")
                return self._send_file(path, name, "application/zip")
            if u.path == "/api/usage.csv":
                return self._send_download(*usage_csv(q.get("profile", "all"), q.get("days", "30")), "text/csv; charset=utf-8")
            routes = {
                "/api/profiles": lambda: profiles_with_exports(),
                "/api/autoexport": lambda: export_status(),
                "/api/projects": lambda: list_projects(),
                "/api/health": lambda: health(q.get("fresh") == "1"),
                "/api/candidates": lambda: candidates(q.get("name", ""), q.get("fresh") == "1"),
                "/api/memory/projects": lambda: memory_projects(q["profile"]),
                "/api/memory/list": lambda: memory_list(q["profile"], q["project"]),
                "/api/memory/file": lambda: memory_read(q["profile"], q["project"], q["file"]),
                "/api/memory/share-plan": lambda: memory_share_plan(q["profile"], q["project"], q["from"]),
                "/api/projects/share-plan": lambda: project_share_plan(q["profile"], q["project"], q["from"]),
                "/api/conversations/continue-plan": lambda: continue_plan(q["profile"], q["project"], q["session"], q["to"]),
                "/api/conversations/projects": lambda: conversation_projects(q["profile"]),
                "/api/conversations": lambda: list_conversations(q["profile"], q["project"]),
                "/api/conversations/view": lambda: conversation_view(q["profile"], q["project"], q["session"]),
                "/api/backups": lambda: list_backups(),
                "/api/backups/changes": lambda: backup_changes(q["name"]),
                "/api/search": lambda: search(q.get("q", "")),
                "/api/usage": lambda: usage(q.get("profile", "all"), q.get("days", "30")),
                "/api/quota": lambda: quota(q["profile"], q.get("fresh") == "1"),
                "/api/accounts": lambda: list_accounts(),
                "/api/quota/history": lambda: quota_history(),
                "/api/quota/prefs": lambda: quota_prefs(),
                "/api/quota/switch": lambda: quota_switch(),
                "/api/compare": lambda: compare(q["a"], q["b"]),
                "/api/projects/merge/preview": lambda: merge_plan(q["project"], q["profile"], q["into"]),
                "/api/projects/move/preview": lambda: move_plan(q["project"], q["from"], q["to"]),
                "/api/sharing": lambda: list_sharing(),
                "/api/sharing/preview": lambda: share_plan(q["profile"], q["item"], q["shared"] == "1"),
                "/api/sharing/everything/preview": lambda: everything_plan(q["profile"], q.get("to") or None, q.get("settings") == "1"),
                "/api/profiles/delete/preview": lambda: delete_plan(q["id"], q.get("merge_into") or None),
                "/api/profiles/rename-folder/preview": lambda: rename_folder_plan(q["id"], q.get("name")),
                "/api/settings/field/all/preview": lambda: setting_all_plan(q["profile"], q["key"]),
                "/api/routing": lambda: routing_state(q["scope"]),
                "/api/local": lambda: local_state(),
                "/api/local/check": lambda: local_check(q["url"], q["model"], q["context"]),  # a GET: up to 3 min, outside the write lock
                "/api/routing/stats": lambda: routing_stats(q.get("profile", "all"), q.get("days", "30")),
                "/api/statusline": lambda: get_statusline(q["profile"]),
                "/api/statusline/preview": lambda: statusline_preview(q["profile"], q.get("parts", ""), q.get("separator", "space"),
                                                                     q.get("colors", "1"), q.get("limits", "used")),
                "/api/statusline/all/preview": lambda: statusline_all_plan(q["profile"]),
                "/api/settings/permissions/all/preview": lambda: permission_all_plan(q["list"], q["rule"]),
                "/api/skills/copy-all/preview": lambda: skill_all_plan(q["profile"], q["name"]),
                "/api/mcp/copy-all/preview": lambda: mcp_all_plan(q["profile"], q["scope"], q["name"]),
                "/api/browser": lambda: browser_status(q["profile"]),
                "/api/browser/local/all/preview": lambda: local_browser_all_plan(),
                "/api/browser/chrome-off/all/preview": lambda: chrome_off_all_plan(),
                "/api/backups/auto": lambda: backup_auto(),
                "/api/templates": lambda: list_templates(),
                "/api/plugins": lambda: list_plugins(q["profile"]),
                "/api/settings": lambda: get_settings(q["profile"]),
                "/api/about": lambda: about(),
                "/api/shell": lambda: shell_state(),
                "/api/shell/which": lambda: shell_which(q.get("path", "")),
                "/api/claude/status": lambda: claude_status(),
                "/api/update": lambda: check_update(),
                "/api/macapp": lambda: linuxapp.app_status() if linuxapp.supported() else app_status(),
                "/api/terminal": lambda: terminal_status(),
                "/api/remotes": lambda: remotes_state(),
                "/api/remotes/check": lambda: op_remote_check(q["id"]),  # a GET: up to 20 s, outside the write lock
                "/api/update/auto": lambda: update_status(),
                "/api/whatsnew": lambda: whats_new(),
                "/api/skills": lambda: list_skills(q["profile"]),
                "/api/agents": lambda: list_agents(q["profile"]),
                "/api/agents/file": lambda: agent_read(q["profile"], q["name"]),
                "/api/agents/copy-all/preview": lambda: agent_all_plan(q["profile"], q["name"]),
                "/api/hooks": lambda: list_hooks(q["profile"]),
                "/api/hooks/copy-all/preview": lambda: hook_all_plan(q["profile"], {k: q.get(k) for k in HOOK_AT}),
                "/api/commands": lambda: list_commands(q["profile"]),
                "/api/commands/file": lambda: command_read(q["profile"], q["name"]),
                "/api/commands/copy-all/preview": lambda: command_copy_plan(q["profile"], q["name"]),
                "/api/keybindings": lambda: get_keybindings(q["profile"]),
                "/api/keybindings/copy-all/preview": lambda: keybindings_all_plan(q["profile"]),
                "/api/storage": lambda: get_storage(q["profile"], q.get("days")),
                "/api/skills/file": lambda: skill_read(q["profile"], q["name"]),
                "/api/mcp": lambda: list_mcp(q["profile"]),
                "/api/connectors": lambda: list_connectors(q["profile"]),
                "/api/github": github_state,
                "/api/folders": lambda: list_folders(q.get("path", ""), q.get("hidden") == "1"),
                "/api/folders/pick": lambda: pick_folder(q.get("start", ""), q.get("prompt") or "Choose a folder"),
                "/api/connectors/check": lambda: connectors_check(q["profile"], q.get("force") == "1"),
                "/api/mcp/server": lambda: mcp_server(q["profile"], q["scope"], q["name"]),
            }
            if u.path not in routes:
                return self._json(404, {"error": "Not found"})
            self._json(200, routes[u.path]())
        except ApiError as e:
            self._json(e.status, {"error": str(e)})
        except KeyError as e:
            self._json(400, {"error": f"Missing parameter: {e}"})
        except Exception as e:  # noqa: BLE001 - the error is shown in the UI
            self._json(500, unexpected_error(e))

    def do_POST(self):
        if not self._guard():
            return
        try:
            u = urlparse(self.path)
            if u.path == "/api/profiles/import":
                return self._json(200, self._import({k: v[0] for k, v in parse_qs(u.query).items()}))
            n = int(self.headers.get("Content-Length") or 0)
            b = json.loads(self.rfile.read(n) or b"{}")
            routes = {
                "/api/projects/move": lambda: op_move(b["project"], b["from"], b["to"]),
                "/api/projects/delete": lambda: op_delete(b["project"], b["profile"]),
                "/api/projects/relink": lambda: op_relink(b["project"], b["profile"], b["path"]),
                "/api/projects/merge": lambda: op_merge(b["project"], b["profile"], b["into"]),
                "/api/rules": lambda: op_rule(b["match"], b["profile"], bool(b.get("exact"))),
                "/api/memory/save": lambda: op_memory_save(b["profile"], b["project"], b["file"], b["content"]),
                "/api/memory/move": lambda: op_memory_move(b["profile"], b["project"], b["file"],
                                                           b["to_profile"], b["to_project"]),
                "/api/memory/delete": lambda: op_memory_delete(b["profile"], b["project"], b["file"]),
                "/api/memory/index-fix": lambda: op_memory_index_fix(b["profile"], b["project"]),
                "/api/sharing/everything": lambda: op_share_everything(b["profile"], b.get("to") or None, bool(b.get("settings"))),
                "/api/memory/share": lambda: op_memory_share(b["profile"], b["project"], b.get("from"), bool(b["shared"])),
                "/api/conversations/move": lambda: op_conversation_move(b["profile"], b["project"], b["session"], b["to"]),
                "/api/conversations/continue": lambda: op_conversation_continue(b["profile"], b["project"], b["session"], b["to"],
                                                                                 bool(b.get("share"))),
                "/api/projects/share": lambda: op_project_share(b["profile"], b["project"], b.get("from"), bool(b["shared"])),
                "/api/conversations/delete": lambda: op_conversation_delete(b["profile"], b["project"], b["session"]),
                "/api/backups/restore": lambda: op_restore(b["name"]),
                "/api/backups/delete": lambda: op_backup_delete(b["name"]),
                "/api/backups/prune": lambda: op_backup_prune(b.get("days")),
                "/api/backups/keep": lambda: op_backup_keep(b["name"], b.get("kept")),
                "/api/backups/auto": lambda: op_backup_auto(b.get("days")),
                "/api/templates/save": lambda: op_template_save(b["profile"], b["name"]),
                "/api/templates/delete": lambda: op_template_delete(b["name"]),
                "/api/templates/create": lambda: op_create_from_template(b["name"], b["label"], b["id"],
                                                                         b.get("share") or []),
                "/api/sharing": lambda: op_share(b["profile"], b["item"], bool(b["shared"])),
                "/api/plugins/enable": lambda: op_plugin_enable(b["profile"], b["plugin"], b.get("enabled")),
                "/api/plugins/copy": lambda: op_plugin_copy(b["profile"], b["plugin"], b["to"]),
                "/api/settings/field": lambda: op_setting(b["profile"], b["key"], b.get("value")),
                "/api/settings/permissions": lambda: op_permissions(b["profile"], b.get("rules") or {}),
                "/api/settings/field/all": lambda: op_setting_all(b["profile"], b["key"]),
                "/api/settings/fields": lambda: op_settings_many(b["profile"], b.get("values")),
                "/api/local/save": lambda: op_local_save(b.get("url"), b.get("model"), b.get("context"), b.get("command"), b.get("harness") or "claude"),
                "/api/local/remove": lambda: op_local_remove(),
                "/api/routing/save": lambda: op_routing_save(b["scope"], b.get("settings")),
                "/api/routing/inherit": lambda: op_routing_inherit(b["scope"], b.get("inherit") is True),
                "/api/routing/reset": lambda: op_routing_reset(b["scope"]),
                "/api/routing/clear": lambda: op_routing_clear(b["scope"]),
                "/api/routing/try": lambda: routing_try(b.get("settings"), b.get("task"), b.get("prompt"), b.get("agent")),
                "/api/statusline": lambda: op_statusline(b["profile"], b),
                "/api/statusline/copy": lambda: op_statusline_copy(b["profile"], b["to"]),
                "/api/statusline/all": lambda: op_statusline_all(b["profile"]),
                "/api/settings/permissions/all": lambda: op_permission_all(b["list"], b["rule"]),
                "/api/settings/raw": lambda: op_settings_raw(b["profile"], b["file"], b["content"]),
                "/api/settings/claude-md": lambda: op_claude_md(b["profile"], b.get("content", "")),
                "/api/settings/global": lambda: op_global(b["profile"], b["key"], b.get("value")),
                "/api/claude/install": lambda: op_install(b.get("method", "")),
                "/api/shell": lambda: op_shell(bool(b["install"])),
                "/api/update": lambda: op_update(),
                "/api/macapp": lambda: linuxapp.op_install_app() if linuxapp.supported() else op_install_app(),
                "/api/terminal": lambda: op_set_terminal(b.get("terminal", "")),
                "/api/terminal/open": lambda: op_open_terminal(b.get("project"), b.get("profile"), b.get("path")),
                "/api/remotes/add": lambda: op_remote_add(b.get("label"), b.get("host"), b.get("command")),
                "/api/remotes/delete": lambda: op_remote_delete(b.get("id")),
                "/api/remotes/open": lambda: op_remote_open(b.get("id")),
                "/api/update/auto": lambda: op_update_check(b.get("enabled")),
                "/api/quota/prefs": lambda: op_quota_prefs(b.get("warn"), b.get("strategy")),
                "/api/skills/save": lambda: op_skill_save(b["profile"], b["name"], b["content"]),
                "/api/skills/state": lambda: op_skill_state(b["profile"], b["name"], b.get("state")),
                "/api/skills/create": lambda: op_skill_create(b["profile"], b["name"], b.get("description", "")),
                "/api/skills/delete": lambda: op_skill_delete(b["profile"], b["name"]),
                "/api/agents/save": lambda: op_agent_save(b["profile"], b.get("fields"), b.get("prompt", ""), b.get("old_name")),
                "/api/agents/save-raw": lambda: op_agent_save_raw(b["profile"], b["name"], b["content"]),
                "/api/agents/delete": lambda: op_agent_delete(b["profile"], b["name"]),
                "/api/agents/copy": lambda: op_agent_copy(b["profile"], b["name"], b["to"]),
                "/api/agents/copy-all": lambda: op_agent_copy_all(b["profile"], b["name"]),
                "/api/hooks/save": lambda: op_hook_save(b["profile"], b.get("hook"), b.get("at")),
                "/api/hooks/delete": lambda: op_hook_delete(b["profile"], b["at"]),
                "/api/hooks/copy": lambda: op_hook_copy(b["profile"], b["at"], b["to"]),
                "/api/hooks/copy-all": lambda: op_hook_copy_all(b["profile"], b["at"]),
                "/api/commands/save": lambda: op_command_save(b["profile"], b["name"], b.get("content"), bool(b.get("new"))),
                "/api/commands/delete": lambda: op_command_delete(b["profile"], b["name"]),
                "/api/commands/copy": lambda: op_command_copy(b["profile"], b["name"], b["to"]),
                "/api/commands/copy-all": lambda: op_command_copy_all(b["profile"], b["name"]),
                "/api/keybindings/save": lambda: op_keybindings_save(b["profile"], b.get("content")),
                "/api/keybindings/delete": lambda: op_keybindings_delete(b["profile"]),
                "/api/keybindings/copy": lambda: op_keybindings_copy(b["profile"], b["to"]),
                "/api/keybindings/copy-all": lambda: op_keybindings_copy_all(b["profile"]),
                "/api/storage/clean": lambda: op_storage_clean(b["profile"], b.get("days"), b.get("categories")),
                "/api/skills/copy": lambda: op_skill_copy(b["profile"], b["name"], b["to"]),
                "/api/skills/copy-all": lambda: op_skill_copy_all(b["profile"], b["name"]),
                "/api/mcp/save": lambda: op_mcp_save(b["profile"], b["scope"], b["name"], b["config"],
                                                     b.get("old_name") or None),
                "/api/mcp/delete": lambda: op_mcp_delete(b["profile"], b["scope"], b["name"]),
                "/api/connectors/set": lambda: op_connector(b["profile"], b["name"], bool(b["enabled"])),
                "/api/connectors/forget": lambda: op_connector_forget(b["profile"], b["name"]),
                "/api/github/account": lambda: op_github_account(b["profile"], b["user"]),
                "/api/github/identity": lambda: op_github_identity(b["profile"], b.get("name"), b.get("email")),
                "/api/github/setup": lambda: op_github_setup(b["profile"]),
                "/api/github/remove": lambda: op_github_remove(b["user"]),
                "/api/github/save": lambda: op_github_save(b.get("changes")),
                "/api/connectors/sync": lambda: op_connectors_sync(b["profile"]),
                "/api/connectors/all": lambda: op_connectors_all(b["profile"], bool(b["enabled"])),
                "/api/mcp/copy": lambda: op_mcp_copy(b["profile"], b["scope"], b["name"], b["to"]),
                "/api/mcp/copy-all": lambda: op_mcp_copy_all(b["profile"], b["scope"], b["name"]),
                "/api/browser/local": lambda: op_local_browser(b["profile"]),
                "/api/browser/local/all": lambda: op_local_browser_all(),
                "/api/browser/chrome-off": lambda: op_chrome_off(b["profile"]),
                "/api/browser/chrome-off/all": lambda: op_chrome_off_all(),
                "/api/profiles/update": lambda: op_update_profile(b["id"], b.get("label"), b.get("command")),
                "/api/profiles/rename-folder": lambda: op_rename_folder(b["id"], b.get("name")),
                "/api/profiles/restore-export": lambda: op_restore_export(b["id"]),
                "/api/autoexport": lambda: op_auto_export(b.get("every")),
                "/api/autoexport/run": lambda: op_run_export(),
                "/api/profiles/delete": lambda: op_delete_profile(b["id"], b.get("merge_into") or None,
                                                                  bool(b.get("force"))),
                "/api/profiles/create": lambda: op_create_profile(
                    b["label"], b["id"], b.get("base") or None,
                    bool(b.get("include_projects")), b.get("share") or []),
            }
            if self.path not in routes:
                return self._json(404, {"error": "Not found"})
            with _lock:
                check_profile_folders(b)
                answer = routes[self.path]()
                if isinstance(answer, dict) and answer.get("backup") and "backup_title" not in answer:
                    answer["backup_title"] = backup_title(answer["backup"])  # Undo says what it undoes
                self._json(200, answer)
        except ApiError as e:
            self._json(e.status, {"error": self._failed(str(e))})
        except KeyError as e:
            self._json(400, {"error": self._failed(f"Missing parameter: {e}")})
        except Exception as e:  # noqa: BLE001
            answer = unexpected_error(e)
            self._json(500, {**answer, "error": self._failed(answer["error"])})

    def _failed(self, error):
        if abort_open_backups(error):
            error += " Some changes were made before the error: restore the incomplete backup to undo them."
        return error
