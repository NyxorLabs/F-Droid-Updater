"""Small authenticated management interface for a fresh deployment.

The unified WSGI server mounts the management interface at /admin/.
No signing material, APK paths, or credentials are returned by the UI.
"""
import base64
import binascii
import hashlib
import hmac
from html import escape
import json
import os
from pathlib import Path
import re
import secrets
import threading
import time
from urllib.parse import parse_qs

from .apk import atomic_json
from .fresh import DEFAULT_DESCRIPTION, validate_repository_settings
from .repository import RepositoryError

MAX_BODY = 16384
FIELDS = ("url", "name", "description", "interval")
DEFAULTS = {"url": "", "name": "F-Droid", "description": DEFAULT_DESCRIPTION, "interval": 21600}


def settings(values):
    if set(values) != set(FIELDS):
        raise ValueError("Unexpected settings fields")
    if any(not isinstance(values[k], str) for k in ("url", "name", "description")):
        raise ValueError("Invalid text values")
    url, name, description = (values[k].strip() for k in ("url", "name", "description"))
    validate_repository_settings(url, name, description)
    interval = values["interval"]
    if isinstance(interval, str) and re.fullmatch(r"[0-9]{1,6}", interval):
        interval = int(interval)
    if type(interval) is not int or not 300 <= interval <= 604800:
        raise ValueError("Interval must be 300 to 604800 seconds")
    return dict(url=url, name=name, description=description, interval=interval)


class Admin:
    def __init__(self, config_dir, bootstrap, username, password):
        if not isinstance(username, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", username):
            raise ValueError("Invalid administrator username")
        if not isinstance(password, str) or not 12 <= len(password) <= 128 or any(ord(c) < 32 for c in password):
            raise ValueError("Set FDROID_ADMIN_PASSWORD to 12–128 printable characters")
        self.directory = Path(config_dir)
        self.bootstrap = Path(bootstrap)
        if self.directory.is_symlink() or not self.directory.is_dir():
            raise ValueError("Management storage must be a dedicated directory")
        if self.bootstrap.is_symlink() or not self.bootstrap.is_dir():
            raise ValueError("Bootstrap storage must be a dedicated directory")
        self.path = self.directory / "settings.json"
        self.expected = hashlib.sha256((username + ":" + password).encode()).digest()
        self.csrf = secrets.token_urlsafe(32)
        self.lock = threading.Lock()
        self.auth_lock = threading.Lock()
        self.failed_auth = {}
        # Do not silently overwrite malformed settings when opening the UI.
        self.read()

    def read(self):
        if self.path.is_symlink():
            raise ValueError("Unsafe settings file")
        if not self.path.exists():
            return None
        if not self.path.is_file() or self.path.stat().st_size > MAX_BODY:
            raise ValueError("Invalid settings file")
        return settings(json.loads(self.path.read_text(encoding="utf-8")))

    def authorized(self, environ):
        value = environ.get("HTTP_AUTHORIZATION", "")
        if not value.startswith("Basic ") or len(value) > 1024:
            return False
        try:
            raw = base64.b64decode(value[6:], validate=True)
        except (ValueError, binascii.Error):
            return False
        return hmac.compare_digest(hashlib.sha256(raw).digest(), self.expected)

    def respond(self, start, status, body, content_type="text/html; charset=utf-8", extra=()):
        payload = body.encode("utf-8")
        headers = [("Content-Type", content_type), ("Content-Length", str(len(payload))),
                   ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff"),
                   ("Referrer-Policy", "no-referrer"),
                   ("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")]
        start(status, headers + list(extra))
        return [payload]

    def page(self, current, message=""):
        values = current or DEFAULTS
        e = lambda k: escape(str(values[k]), quote=True)
        status = "Repository data exists; initialization is locked." if self.identity_exists() else (
            "Settings saved. Add GitHub sources in the next development version." if current else
            "Not configured. Save repository settings to get started.")
        disabled = " disabled" if self.identity_exists() else ""
        source = "https://github.com/NyxorLabs/F-Droid-Updater"
        revision = os.environ.get("FDROID_SOURCE_REVISION", "")
        if re.fullmatch(r"[0-9a-f]{40}", revision):
            source += "/tree/" + revision
        return f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>F-Droid Updater · Administration</title>
<style>
:root{{color-scheme:light dark;font:16px system-ui}}body{{margin:0}}main{{max-width:760px;margin:auto;padding:28px 18px}}
header{{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}}
section{{border:1px solid #8886;border-radius:12px;padding:20px;margin-top:20px}}h1{{font-size:1.55rem}}
label{{display:block;margin:14px 0 5px}}input,textarea,button{{font:inherit;box-sizing:border-box}}
input,textarea{{width:100%;padding:10px;border:1px solid #888;border-radius:7px;background:transparent}}
button{{margin-top:18px;padding:10px 20px;border:0;border-radius:7px;background:#357c45;color:white}}
.note{{opacity:.85}}a{{color:inherit}}
</style><main><header><h1>F-Droid Updater</h1><a href="/">Public repository</a></header>
<p>Administration / Управление</p><section><h2>Repository status</h2><p>{escape(status)}</p>
<p class="note">This preview configures the repository. Automatic downloads in managed mode are not enabled yet.</p></section>
<section><h2>Repository settings</h2><p role="status">{escape(message)}</p>
<form action="/admin/settings" method="post">
<input type="hidden" name="csrf" value="{self.csrf}">
<fieldset{disabled} style="border:0;padding:0;margin:0">
<label for="url">Public HTTPS repository URL</label><input id="url" name="url" type="url" required maxlength="2048" placeholder="https://fdroid.example.org/fdroid/repo" value="{e("url")}">
<label for="name">Name</label><input id="name" name="name" required maxlength="100" value="{e("name")}">
<label for="description">Description</label><textarea id="description" name="description" required maxlength="1000" rows="3">{e("description")}</textarea>
<label for="interval">Update interval (seconds)</label><input id="interval" name="interval" type="number" min="300" max="604800" required value="{e("interval")}">
<button type="submit">Save settings</button></fieldset></form></section>
<footer><p><a href="{source}">Source code (GPL-3.0-only)</a> · <a href="https://github.com/NyxorLabs/F-Droid-Updater/releases">Release source materials and licenses</a></p></footer></main></html>"""

    def identity_exists(self):
        path = self.bootstrap / "initialized"
        return path.exists() or path.is_symlink()

    def __call__(self, environ, start):
        path, method = environ.get("PATH_INFO", ""), environ.get("REQUEST_METHOD", "")
        if path == "/health" and method == "GET":
            return self.respond(start, "200 OK", "ok\n", "text/plain; charset=utf-8")
        if path not in ("/admin/", "/admin/settings"):
            return self.respond(start, "404 Not Found", "Not found", "text/plain; charset=utf-8")
        if not self.authorized(environ):
            # Bound failed attempts even without Nginx. Use the actual peer,
            # never an arbitrary client-supplied forwarding header.
            peer = environ.get("REMOTE_ADDR", "")[:128]
            now = time.monotonic()
            with self.auth_lock:
                self.failed_auth = {k: v for k, v in self.failed_auth.items() if now - v[0] < 60}
                if peer not in self.failed_auth and len(self.failed_auth) >= 1024:
                    return self.respond(start, "429 Too Many Requests", "Try again later",
                                        extra=[("Retry-After", "60")])
                since, count = self.failed_auth.get(peer, (now, 0))
                self.failed_auth[peer] = (since, min(count + 1, 21))
                if count >= 20:
                    return self.respond(start, "429 Too Many Requests", "Try again later",
                                        extra=[("Retry-After", "60")])
            return self.respond(start, "401 Unauthorized", "Authentication required",
                                "text/plain; charset=utf-8",
                                [("WWW-Authenticate", 'Basic realm="F-Droid Updater", charset="UTF-8"')])
        if path == "/admin/" and method == "GET":
            with self.lock:
                try:
                    current = self.read()
                except (ValueError, OSError, RepositoryError):
                    return self.respond(start, "503 Service Unavailable",
                                        "Invalid persisted settings; recover without overwriting them.")
            return self.respond(start, "200 OK", self.page(current))
        if path != "/admin/settings" or method != "POST":
            return self.respond(start, "405 Method Not Allowed", "Method not allowed",
                                extra=[("Allow", "POST" if path == "/admin/settings" else "GET")])
        if environ.get("CONTENT_TYPE", "").split(";", 1)[0].strip().lower() != "application/x-www-form-urlencoded":
            return self.respond(start, "415 Unsupported Media Type", "Unsupported form")
        try:
            length = int(environ.get("CONTENT_LENGTH", ""))
            if not 0 < length <= MAX_BODY:
                raise ValueError()
            raw = environ["wsgi.input"].read(length)
            if len(raw) != length:
                raise ValueError()
            form = parse_qs(raw.decode("utf-8"), keep_blank_values=True, strict_parsing=True,
                            max_num_fields=5, encoding="utf-8", errors="strict")
            if set(form) != set(FIELDS) | {"csrf"} or any(len(v) != 1 for v in form.values()):
                raise ValueError()
        except (ValueError, UnicodeError):
            return self.respond(start, "400 Bad Request", "Invalid form")
        if not hmac.compare_digest(form["csrf"][0].encode("utf-8"), self.csrf.encode("ascii")):
            return self.respond(start, "403 Forbidden", "Invalid form token")
        with self.lock:
            try:
                current = self.read()
            except (ValueError, OSError, RepositoryError):
                return self.respond(start, "503 Service Unavailable", "Invalid persisted settings")
            if self.identity_exists():
                return self.respond(start, "409 Conflict", self.page(current, "Existing identity must not be reinitialized."))
            try:
                candidate = settings({k: form[k][0] for k in FIELDS})
                atomic_json(self.path, candidate)
            except (ValueError, RepositoryError) as exc:
                return self.respond(start, "400 Bad Request", self.page(current, str(exc)))
            except OSError:
                return self.respond(start, "503 Service Unavailable", "Settings could not be saved")
        return self.respond(start, "303 See Other", "", extra=[("Location", "/admin/")])


def run_admin(config_dir, bootstrap):
    from waitress import serve
    admin = Admin(config_dir, bootstrap, os.environ.get("FDROID_ADMIN_USER", "admin"),
                  os.environ.get("FDROID_ADMIN_PASSWORD", ""))
    serve(admin, host="0.0.0.0", port=8081, threads=4, channel_timeout=30,
          max_request_body_size=MAX_BODY, expose_tracebacks=False)
