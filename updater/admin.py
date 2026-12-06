"""Small authenticated management interface for a fresh deployment.

The unified WSGI server mounts the management interface at /admin/.
No signing material, APK paths, or credentials are returned by the UI.
"""
import base64
import binascii
from dataclasses import replace
import hashlib
import hmac
from html import escape
import json
import math
import os
from pathlib import Path
import re
import secrets
import threading
import time
from urllib.parse import parse_qs, urlsplit

from .apk import atomic_json, VerificationError
from .admin_i18n import LANG, language, t, error
from .github import GitHub, TransferError
from .discover import inspect_selected, VariantConflict, review_patterns, check_existing_filters
from .sources import normalize_repository
from .fresh import DEFAULT_DESCRIPTION, validate_repository_settings
from .repository import RepositoryError
from .repo_icon import MAX_ICON_FORM, icon_bytes, parse_icon_form, reset_icon, save_icon
from .config import ConfigError, RELEASE_CHANNELS, valid_release_tag, validate_release_policy
from .sources import Sources, SOURCE_FIELDS, POLICY_FIELDS

# A fixed inline script is allowed by its CSP hash, not unsafe-inline.
ADMIN_SCRIPT = """(() => {
  const reset = (only = null) => {
    (only ? [only] : document.querySelectorAll('form[data-submitting]')).forEach(form => {
      delete form.dataset.submitting;
      form.removeAttribute('aria-busy');
      form.querySelectorAll('button[data-original-label]').forEach(button => {
        button.textContent = button.dataset.originalLabel;
        delete button.dataset.originalLabel;
        button.disabled = false;
      });
      const notice = form.querySelector('[data-submit-status]');
      if (notice) notice.remove();
    });
  };
  const address = document.getElementById('url');
  const preview = document.getElementById('repository-url');
  const updatePreview = () => {
    const value = address.value.trim();
    if (!value) {
      preview.textContent = '—';
      return;
    }
    try {
      const parsed = new URL(value);
      if (parsed.protocol !== 'https:' || !parsed.hostname ||
          parsed.username || parsed.password || parsed.port ||
          /[\\s\\\\?#]/.test(value) ||
          !['/', '/repo', '/fdroid/repo'].includes(parsed.pathname)) {
        throw new Error('Invalid URL');
      }
      preview.textContent = parsed.pathname === '/' ?
        value.replace(/\\/$/, '') + '/fdroid/repo' : value;
    } catch (_) {
      preview.textContent = '—';
    }
  };
  if (address && preview) {
    address.addEventListener('input', updatePreview);
  }
  const refreshStatus = async () => {
    const panel = document.getElementById('live-update-status');
    if (!panel) return;
    try {
      const response = await fetch('/admin/status', {cache: 'no-store', credentials: 'same-origin'});
      if (!response.ok) return;
      panel.innerHTML = await response.text();
    } catch (_) {
      // Keep the last known state if the connection temporarily fails.
    }
  };
  if (document.getElementById('live-update-status')) {
    window.setInterval(refreshStatus, 3000);
  }
  const focusWorkflow = root => {
    const target = root.querySelector('#certificate-review, #release-picker, #release-history, #source-discovery') || root;
    target.setAttribute('tabindex', '-1');
    target.focus({preventScroll: true});
    target.scrollIntoView({block: 'start'});
  };
  const submitDiscovery = async (form, payload) => {
    const root = document.getElementById('source-workflow');
    try {
      const response = await fetch(form.action, {
        method: 'POST', credentials: 'same-origin', cache: 'no-store',
        body: payload
      });
      if (new URL(response.url).origin !== location.origin ||
          ![200, 400].includes(response.status)) throw new Error('Discovery failed');
      const html = await response.text();
      const page = new DOMParser().parseFromString(html, 'text/html');
      const next = page.getElementById('source-workflow');
      if (!next || !root || !root.isConnected) throw new Error('Missing discovery result');
      const replacement = document.importNode(next, true);
      root.replaceWith(replacement);
      focusWorkflow(replacement);
      refreshStatus();
    } catch (_) {
      reset(form);
      const notice = document.createElement('p');
      notice.dataset.submitStatus = '';
      notice.setAttribute('role', 'alert');
      notice.className = 'error';
      notice.textContent = document.body.dataset.discoveryError;
      form.append(notice);
    }
  };
  const workflow = document.getElementById('source-workflow');
  if (workflow && workflow.dataset.wizard === 'true') focusWorkflow(workflow);
  window.addEventListener('pageshow', () => reset());
  document.addEventListener('submit', event => {
    const form = event.target;
    if (form.dataset.submitting) {
      event.preventDefault();
      return;
    }
    const picker = form.action.endsWith('/admin/discover/add');
    if (picker && !form.querySelector('input[name="asset"]:checked')) {
      event.preventDefault();
      let notice = form.querySelector('[data-submit-status]');
      if (!notice) {
        notice = document.createElement('p');
        notice.dataset.submitStatus = '';
        notice.setAttribute('role', 'alert');
        notice.className = 'error';
        form.append(notice);
      }
      notice.textContent = document.body.dataset.selectMessage;
      return;
    }
    const finding = form.action.endsWith('/admin/discover');
    const confirming = form.action.endsWith('/admin/discover/confirm');
    const partial = (finding || picker || confirming) && document.getElementById('source-workflow');
    const payload = partial ? new URLSearchParams(new FormData(form)) : null;
    if (partial) event.preventDefault();
    form.dataset.submitting = 'true';
    form.setAttribute('aria-busy', 'true');
    const message = picker ? document.body.dataset.inspectMessage :
      finding ? document.body.dataset.findMessage : document.body.dataset.saveMessage;
    form.querySelectorAll('button').forEach(button => {
      button.dataset.originalLabel = button.textContent;
      button.textContent = message;
      button.disabled = true;
    });
    let notice = form.querySelector('[data-submit-status]');
    if (!notice) {
      notice = document.createElement('p');
      notice.dataset.submitStatus = '';
      form.append(notice);
    }
    notice.className = 'busy';
    notice.setAttribute('role', 'status');
    notice.setAttribute('aria-live', 'polite');
    notice.textContent = document.body.dataset.waitMessage;
    if (partial) submitDiscovery(form, payload);
  });
})();"""
SCRIPT_HASH = base64.b64encode(hashlib.sha256(ADMIN_SCRIPT.encode("utf-8")).digest()).decode("ascii")

MAX_BODY = 16384
AUTH_WINDOW = 60
AUTH_PEER_FAILURES = 20
AUTH_GLOBAL_FAILURES = 200
AUTH_MAX_PEERS = 1024
FIELDS = ("url", "name", "description", "interval")
DEFAULTS = {"url": "", "name": "F-Droid", "description": DEFAULT_DESCRIPTION, "interval": 21600}


PUBLIC_PATH = "/fdroid/repo"


def public_repository_url(value):
    """Expand a site URL only at the UI boundary; keep legacy full URLs intact."""
    if not isinstance(value, str):
        raise ValueError("Invalid public HTTPS server URL")
    value = value.strip()
    try:
        parts = urlsplit(value)
        if (len(value) > 2048 or parts.scheme != "https" or not parts.hostname
                or parts.username is not None or parts.password is not None
                or parts.port not in (None, 443) or parts.query or parts.fragment
                or any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in value)
                or any(c in value for c in "\\?#")
                or parts.path not in ("", "/", "/repo", PUBLIC_PATH)):
            raise ValueError()
    except ValueError:
        raise ValueError("Invalid public HTTPS server URL") from None
    if parts.path in ("", "/"):
        value = value.rstrip("/") + PUBLIC_PATH
    if len(value) > 2048:
        raise ValueError("Invalid public HTTPS server URL")
    return value


def server_url_for_display(url):
    # The canonical default can be shortened without changing its meaning.
    # A legacy /repo path must remain explicit when saving it again.
    return url[:-len(PUBLIC_PATH)] if url.endswith(PUBLIC_PATH) else url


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
    def __init__(self, config_dir, bootstrap, username, password, *, work=None, github=None):
        if not isinstance(username, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", username):
            raise ValueError("Invalid administrator username")
        if (not isinstance(password, str) or not 6 <= len(password) <= 128
                or not password.isprintable()
                or not re.search(r"[A-Z]", password) or not re.search(r"[a-z]", password)
                or not re.search(r"[0-9]", password) or not any(c in "!@#$%^&*-_" for c in password)):
            raise ValueError("FDROID_ADMIN_PASSWORD: 6–128 printable characters, A-Z, a-z, 0-9 and one of !@#$%^&*-_ required")
        self.directory = Path(config_dir)
        self.bootstrap = Path(bootstrap)
        if self.directory.is_symlink() or not self.directory.is_dir():
            raise ValueError("Management storage must be a dedicated directory")
        if self.bootstrap.is_symlink() or not self.bootstrap.is_dir():
            raise ValueError("Bootstrap storage must be a dedicated directory")
        self.path = self.directory / "settings.json"
        self.sources = Sources(self.directory)
        self.work = Path(work) if work is not None else self.directory
        self.github = github or GitHub(token=os.environ.get("GITHUB_TOKEN") or None)
        self.discovery = {}
        self.reviews = {}
        self.discovery_lock = threading.Lock()
        self.worker = None
        self.isolated = False
        self.expected = hashlib.sha256((username + ":" + password).encode()).digest()
        self.csrf = secrets.token_urlsafe(32)
        self.lock = threading.Lock()
        self.auth_lock = threading.Lock()
        self.failed_auth = {}
        self.global_failed_auth = None
        # Do not silently overwrite malformed settings when opening the UI.
        self.read()
        self.sources.read()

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

    def authenticate(self, environ):
        """Return (authenticated, retry_after). Gate before credential verification.

        Only the server-provided transport peer is trusted. The lock covers
        both the budget check and the short credential verification so
        parallel requests cannot race past the failure limit.
        """
        if not environ.get("HTTP_AUTHORIZATION"):
            # A browser's initial Basic challenge is not a password guess.
            return False, None
        peer = environ.get("REMOTE_ADDR", "")[:128]
        with self.auth_lock:
            now = time.monotonic()
            self.failed_auth = {
                k: v for k, v in self.failed_auth.items() if now - v[0] < AUTH_WINDOW
            }
            global_window = self.global_failed_auth
            if global_window is None or now - global_window[0] >= AUTH_WINDOW:
                global_window = (now, 0)
                self.global_failed_auth = global_window
            since, failures = self.failed_auth.get(peer, (now, 0))
            waits = []
            if global_window[1] >= AUTH_GLOBAL_FAILURES:
                waits.append(global_window[0] + AUTH_WINDOW - now)
            if failures >= AUTH_PEER_FAILURES:
                waits.append(since + AUTH_WINDOW - now)
            if peer not in self.failed_auth and len(self.failed_auth) >= AUTH_MAX_PEERS:
                waits.append(min(v[0] for v in self.failed_auth.values()) + AUTH_WINDOW - now)
            if waits:
                # A rejected request must not run the verifier, allocate a
                # peer entry, or extend any existing failure window.
                return False, max(1, math.ceil(max(waits)))
            if self.authorized(environ):
                # Successful polling must not replenish the budget for other
                # clients sharing this proxy's transport peer.
                return True, None
            self.failed_auth[peer] = (since, failures + 1)
            self.global_failed_auth = (global_window[0], global_window[1] + 1)
            return False, None

    def respond(self, start, status, body, content_type="text/html; charset=utf-8", extra=()):
        payload = body if isinstance(body, bytes) else t(body).encode("utf-8")
        headers = [("Content-Type", content_type), ("Content-Length", str(len(payload))),
                   ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff"),
                   ("Referrer-Policy", "no-referrer"),
                   ("Content-Security-Policy", f"default-src 'none'; script-src 'sha256-{SCRIPT_HASH}'; style-src 'unsafe-inline'; img-src 'self'; connect-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")]
        start(status, headers + list(extra))
        return [payload]

    def icon_panel(self):
        disabled = " disabled" if self.identity_exists() and self.worker is None else ""
        return (f'<h3>{t("Repository icon")}</h3>'
                f'<img src="/admin/icon.png" width="96" height="96" style="object-fit:contain" alt="{t("Configured repository icon")}">'
                f'<p class="note">{t("PNG up to 2 MiB, 16–1024 pixels per side; larger icons are scaled to 512 pixels. The signed index is updated automatically.")}</p>'
                '<form action="/admin/icon/upload" method="post" enctype="multipart/form-data">'
                f'<input type="hidden" name="csrf" value="{self.csrf}">'
                f'<label>{t("Choose PNG")}<input type="file" name="icon" accept="image/png,.png" required{disabled}></label>'
                f'<button type="submit"{disabled}>{t("Upload icon")}</button></form>'
                '<form action="/admin/icon/reset" method="post">'
                f'<input type="hidden" name="csrf" value="{self.csrf}">'
                f'<button type="submit"{disabled}>{t("Restore default icon")}</button></form>')

    def upload_icon(self, environ, start):
        try:
            length = int(environ.get("CONTENT_LENGTH", ""))
            if not 0 < length <= MAX_ICON_FORM:
                raise ValueError("Invalid form")
            raw = environ["wsgi.input"].read(length)
            if len(raw) != length:
                raise ValueError("Invalid form")
            csrf, payload = parse_icon_form(environ.get("CONTENT_TYPE", ""), raw)
        except (ValueError, UnicodeError):
            return self.respond(start, "400 Bad Request", "Invalid form")
        if not hmac.compare_digest(csrf, self.csrf.encode("ascii")):
            return self.respond(start, "403 Forbidden", "Invalid form token")
        with self.lock:
            if self.identity_exists() and self.worker is None:
                return self.respond(start, "409 Conflict", "Update worker unavailable")
            try:
                current, apps = self.read(), self.sources.read()
            except (ValueError, OSError, RepositoryError):
                return self.respond(start, "503 Service Unavailable", "Invalid persisted settings")
            try:
                save_icon(self.directory, payload)
                self.notify_worker()
            except RepositoryError as exc:
                return self.respond(start, "400 Bad Request", self.page(current, str(exc), apps))
            except (ValueError, OSError):
                return self.respond(start, "503 Service Unavailable", "Settings could not be saved")
        return self.respond(start, "303 See Other", "", extra=[("Location", "/admin/#repository-settings")])

    def channel_label(self, channel):
        labels = {"stable": "Stable releases only", "prerelease": "Pre-releases only (Pre-release)",
                  "all": "All releases (Stable, Alpha, Beta, RC and others)", "fixed": "Fixed release"}
        return t(labels[channel])

    def channel_select(self, channel="stable"):
        options = "".join(f'<option value="{value}"{" selected" if value == channel else ""}>{self.channel_label(value)}</option>'
                          for value in ("stable", "all", "prerelease", "fixed"))
        return f'<label>{t("Update channel")}<select name="release_channel">{options}</select></label>'

    def discovery_form(self, repository="", channel="stable", problem=""):
        alert = f'<p class="error" role="alert">{escape(problem)}</p>' if problem else ""
        return (f'<section id="source-discovery"><h3>{t("Add application")}</h3>{alert}'
                '<form action="/admin/discover" method="post">'
                f'<input type="hidden" name="csrf" value="{self.csrf}">'
                f'<label>{t("GitHub URL")}<input name="repository" required maxlength="256" '
                f'value="{escape(repository, quote=True)}" placeholder="https://github.com/owner/app/releases"></label>'
                f'{self.channel_select(channel)}'
                f'<p class="note">{t("Select which releases to use for automatic updates. APKs are shown from the newest release in the chosen channel. Fixed release opens the history instead.")}</p>'
                f'<button type="submit">{t("Find APKs")}</button></form></section>')

    def variant_panel(self, app, editable):
        blocks = [f'<details class="source-filters"><summary>{t("Manage APK variants")}</summary>'
                  f'<p class="note">{t("Variant numbers and publication history are permanent. Pausing keeps APKs available; removal excludes them from the next successful index.")}</p>']
        for slot, pattern in enumerate(app.patterns, 1):
            state = app.variant_state(slot - 1)
            label = {"enabled": "Updates enabled", "paused": "Updates paused", "removed": "Variant removed"}[state]
            prefix = ('<form action="/admin/sources/variant" method="post">'
                      f'<input type="hidden" name="csrf" value="{self.csrf}">'
                      f'<input type="hidden" name="id" value="{escape(app.id, quote=True)}">'
                      f'<input type="hidden" name="slot" value="{slot}">')
            blocks.append(f'<div class="variant-card"><h4>{t("Variant")} {slot}</h4>'
                          f'<span class="source-state" data-state="{state}">{t(label)}</span>')
            if editable:
                blocks.append(prefix + '<input type="hidden" name="action" value="save">'
                              f'<label>{t("APK filename filter (regular expression)")}'
                              f'<input name="pattern" value="{escape(pattern, quote=True)}" required maxlength="256"></label>'
                              f'<button type="submit">{t("Save filter")}</button></form>')
                action, caption = {"enabled": ("pause", "Pause variant"), "paused": ("resume", "Resume variant"),
                                   "removed": ("restore", "Restore variant")}[state]
                blocks.append(prefix + f'<input type="hidden" name="action" value="{action}">'
                              f'<button class="source-secondary" type="submit">{t(caption)}</button></form>')
                if state != "removed":
                    blocks.append(prefix + '<input type="hidden" name="action" value="remove">'
                                  '<label><input style="width:auto" type="checkbox" name="confirm" value="yes" required> '
                                  f'{t("Remove only this variant from the next public index.")}</label>'
                                  f'<button class="source-danger" type="submit">{t("Remove variant")}</button></form>')
            else:
                blocks.append(f'<p><code>{escape(pattern)}</code></p>')
            blocks.append('</div>')
        blocks.append('</details>')
        return "".join(blocks)

    def source_panel(self, apps, locked):
        def form(app=None):
            data = vars(app) if app else {"keep_versions": 3, "asset_pattern": r".*\.apk$"}
            e = lambda key: escape(str(data.get(key) or ""), quote=True)
            original = e("id") if app else ""
            fields = [
                ("repository", "GitHub repository or URL", "https://github.com/owner/repo", 256, True),
                ("id", "Android package ID", "org.example.app", 256, True),
                ("asset_pattern", "APK filename filter (regular expression)", r".*\.apk$", 256, True),
                ("keep_versions", "Versions to retain (1–100)", "3", 3, True),
                ("signer_sha256", "Trusted Android signer SHA-256", "", 95, True),
                ("gpg_fingerprint", "Trusted GPG fingerprint (optional)", "", 80, False),
            ]
            # Existing source filters are managed only in their permanent
            # variant slots. Do not send a stale hidden copy with settings.
            if app:
                fields = [field for field in fields if field[0] != "asset_pattern"]
            inputs = "".join(
                f'<label>{t(label)}<input name="{key}" value="{e(key)}" maxlength="{limit}" '
                f'placeholder="{escape(hint, quote=True)}"{" required" if needed else ""}{" readonly" if app and locked and key in ("id", "signer_sha256") else ""}></label>'
                for key, label, hint, limit, needed in fields)
            return (f'<form action="/admin/sources/save" method="post">'
                    f'<input type="hidden" name="csrf" value="{self.csrf}">'
                    f'<input type="hidden" name="original" value="{original}">'
                    f'{inputs}{self.channel_select(data.get("release_channel", "stable"))}'
                    f'<label>{t("Release tag (fixed version only)")}<input name="release_tag" value="{e("release_tag")}" maxlength="128" placeholder="android/v2.4.4"></label>'
                    f'<p class="note">{t("Changing the channel never downgrades a published APK.")}</p>'
                    f'<button type="submit">{t("Save changes" if app else "Add source")}</button></form>')
        output = []
        if not locked or self.worker is not None:
            output.append(self.discovery_form())
            output.append(f'<p class="workflow-shortcut"><a href="#configured-sources">{t("Configured sources")} ({len(apps)})</a></p>')
        output.append(f'<section id="configured-sources" class="sources-panel"><h2>{t("GitHub sources")} ({len(apps)})</h2>')
        if not apps:
            output.append(f'<p>{t("No applications configured.")}</p>')
        output.append('<div class="source-list">')
        for app in apps:
            state = "removed" if app.removed else "enabled" if app.enabled else "paused"
            state_label = {"removed": "Source removed", "enabled": "Updates enabled", "paused": "Updates paused"}[state]
            name = escape(app.repository.split("/", 1)[1])
            repo = escape(app.repository, quote=True)
            channel = escape(self.channel_label(app.release_channel))
            if app.release_channel == "fixed":
                channel += " · " + escape(app.release_tag)
            output.append(
                '<article class="source-card">'
                '<div class="source-heading"><div class="source-identity">'
                f'<h3>{name}</h3><div class="source-package">{escape(app.id)}</div></div>'
                f'<span class="source-state" data-state="{state}">{t(state_label)}</span></div>'
                f'<a class="source-repo" href="https://github.com/{repo}/releases" target="_blank" rel="noopener noreferrer">{repo} ↗</a>'
                '<dl class="source-meta">'
                f'<div class="source-channel"><dt>{t("Update channel")}</dt><dd>{channel}</dd></div>'
                f'<div><dt>{t("APK variants")}</dt><dd>{len(app.patterns)}</dd></div>'
                f'<div><dt>{t("Versions per variant")}</dt><dd>{app.keep_versions}</dd></div>'
                '</dl>'
                f'<details class="source-settings"><summary>{t("Source settings")}</summary><div class="source-settings-body">')
            output.append(self.variant_panel(app, not app.removed and (not locked or self.worker is not None)))
            if not locked or self.worker is not None:
                output.append(form(app))
                action = ("restore" if app.removed else "toggle") if locked else "delete"
                button = ("Restore application" if app.removed else "Pause downloads" if app.enabled else "Resume downloads") if locked else "Remove source"
                output.append(f'<div class="source-actions"><form action="/admin/sources/{action}" method="post">'
                              f'<input type="hidden" name="csrf" value="{self.csrf}">'
                              f'<input type="hidden" name="id" value="{escape(app.id, quote=True)}">'
                              f'<button class="{"source-danger" if action == "delete" else "source-secondary"}" type="submit">{t(button)}</button></form></div>')
                if locked and not app.removed:
                    output.append(f'<p>{t("Pausing keeps published APKs available.")}</p>')
                    output.append(f'<form action="/admin/sources/remove" method="post">'
                                  f'<input type="hidden" name="csrf" value="{self.csrf}">'
                                  f'<input type="hidden" name="id" value="{escape(app.id, quote=True)}">'
                                  '<label><input style="width:auto" type="checkbox" name="confirm" value="yes" required>'
                                  f' {t("Remove this application and all its APK variants from the next public index.")}</label>'
                                  f'<button class="source-danger" type="submit">{t("Remove from repository")}</button></form>')
                elif app.removed:
                    output.append(f'<p>{t("Removed from future publications. Signer and version history are retained for restoration.")}</p>')
            output.append("</div></details></article>")
        output.append("</div>")
        if not locked or self.worker is not None:
            output.append(f'<details><summary>{t("Advanced: manual source")}</summary>' + form() + '</details>')
        output.append(f'<p class="note">{t("Selected APKs are inspected before saving. First-use trust does not establish developer identity. Optional GPG key import in the browser is pending.")}</p></section>')
        return "".join(output)

    def page(self, current, message="", apps=None, wizard=""):
        values = current or DEFAULTS
        if apps is None:
            apps = self.sources.read()
        e = lambda k: escape(str(values[k]), quote=True)
        server_url = escape(server_url_for_display(values["url"]), quote=True)
        status = "Existing Android signer pins are locked. The public URL can be changed without replacing the signing key." if self.identity_exists() else (
            "Settings saved. Configure GitHub sources below." if current else
            "Not configured. Save repository settings to get started.")
        disabled = " disabled" if self.identity_exists() and self.worker is None else ""
        url_locked = " readonly" if self.identity_exists() and self.worker is None else ""
        url_confirmation = (
            f'<label><input type="checkbox" name="confirm_url" value="yes"> {t("Confirm repository address change")}</label>'
            f'<p class="note">{t("Changing the address republishes the signed index with the existing key. Configure HTTPS and update clients or keep the old address reachable.")}</p>'
            if self.identity_exists() and self.worker is not None else "")
        controls = self.update_panel()
        source = "https://github.com/NyxorLabs/F-Droid-Updater"
        revision = os.environ.get("FDROID_SOURCE_REVISION", "")
        if re.fullmatch(r"[0-9a-f]{40}", revision):
            source += "/tree/" + revision
        return f"""<!doctype html>
<html lang="{LANG.get()}"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>F-Droid Updater · {t("Administration")}</title>
<style>
:root{{color-scheme:light dark;font:16px system-ui}}
*,*::before,*::after{{box-sizing:border-box}}
body{{margin:0;overflow-wrap:anywhere}}main{{max-width:796px;margin:auto;padding:28px 18px;min-width:0}}
fieldset,form,section,details,output,code{{min-width:0;max-width:100%}}
code,output,pre{{overflow-wrap:anywhere;white-space:pre-wrap}}
.admin-navigation{{display:flex;flex-wrap:wrap;gap:8px;margin:12px 0}}
.admin-navigation a,.workflow-shortcut a{{display:inline-flex;align-items:center;min-height:44px;padding:8px 12px;border:1px solid #8888;border-radius:8px;text-decoration:none}}
.admin-navigation a:hover,.workflow-shortcut a:hover{{background:#8882}}
#repository-status,#repository-settings,#source-workflow,#configured-sources{{scroll-margin-top:12px}}
#configured-sources .source-list{{grid-template-columns:minmax(0,1fr)}}
header{{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}}
section{{border:1px solid #8886;border-radius:12px;padding:20px;margin-top:20px}}h1{{font-size:1.55rem}}
label{{display:block;margin:14px 0 5px}}input,textarea,button,select{{font:inherit;box-sizing:border-box}}
input,textarea,select{{width:100%;min-width:0;max-width:100%;padding:10px;border:1px solid #888;border-radius:7px;background:transparent}}
input[type=checkbox]{{width:auto;min-width:18px;height:18px;accent-color:#357c45}}
button{{max-width:100%;white-space:normal;overflow-wrap:anywhere}}
.apk-choice{{display:flex;align-items:flex-start;gap:10px;padding:10px 0;margin:0;border-bottom:1px solid #8884;min-height:44px}}
.apk-choice input{{flex:none;margin:3px 0 0}}
.apk-choice span{{min-width:0;overflow-wrap:anywhere}}
.apk-choice small{{display:block;opacity:.8;margin-top:3px}}
button{{margin-top:18px;padding:10px 20px;border:0;border-radius:7px;background:#357c45;color:white;cursor:pointer;transition:background .15s,opacity .15s}}
button:hover:not(:disabled){{background:#286337}}button:active:not(:disabled){{transform:translateY(1px)}}
button:focus-visible,a:focus-visible{{outline:2px solid #6abf78;outline-offset:3px}}
button:disabled,fieldset:disabled button{{cursor:not-allowed;opacity:.65}}
summary,label:has(input[type=checkbox]),input[type=checkbox]{{cursor:pointer}}
.source-list{{display:grid;gap:12px}}
.source-card{{border:1px solid #8886;border-radius:10px;padding:14px;min-width:0;background:#8881;overflow-wrap:anywhere}}
.source-heading{{display:flex;align-items:flex-start;justify-content:space-between;gap:8px 14px;flex-wrap:wrap}}
.source-identity{{min-width:0;flex:1 1 190px}}
.source-identity h3{{margin:0 0 4px;font-size:1.12rem;line-height:1.3}}
.source-package,.source-repo{{font-size:.84rem;opacity:.82}}
.source-repo{{display:inline-block;margin-top:8px;text-underline-offset:3px}}
.source-state{{font-size:.78rem;border:1px solid #8888;border-radius:999px;padding:4px 9px;white-space:normal}}
.source-state[data-state=enabled]{{background:#357c4520;border-color:#357c4580}}
.source-state[data-state=paused]{{background:#a8791720;border-color:#a8791780}}
.source-state[data-state=removed]{{background:#bd4d4d20;border-color:#bd4d4d80}}
.source-meta{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px 16px;margin:12px 0}}
.source-channel{{grid-column:1/-1}}
.source-meta dt{{font-size:.78rem;opacity:.75;margin-bottom:3px}}
.source-meta dd{{margin:0;font-size:.9rem;font-weight:550}}
.source-settings{{border-top:1px solid #8885;margin-top:10px}}
.source-settings>summary{{padding:11px 2px 0;font-size:.9rem;font-weight:600}}
.source-settings>summary:focus-visible,.source-filters>summary:focus-visible{{outline:2px solid #6abf78;outline-offset:3px}}
.source-settings[open]>summary{{padding-bottom:10px}}
.source-settings-body{{border-top:1px solid #8883;padding-top:4px}}
.source-filters{{margin-top:12px;font-size:.85rem}}
.source-filters ul{{padding-inline-start:20px;overflow-wrap:anywhere}}
.variant-card{{border:1px solid #8885;border-radius:8px;padding:12px;margin:12px 0;overflow-wrap:anywhere}}
.variant-card h4{{margin:0 0 8px}}
.source-actions{{margin-top:14px;padding-top:4px;border-top:1px solid #8885}}
button.source-secondary{{background:transparent;color:inherit;border:1px solid #8888}}
button.source-secondary:hover:not(:disabled){{background:#8882}}
button.source-danger{{background:transparent;color:inherit;border:1px solid #bd4d4d}}
button.source-danger:hover:not(:disabled){{background:#bd4d4d22}}
@media(max-width:480px){{main{{padding:18px 10px}}section{{padding:12px}}.source-card{{padding:12px}}.source-identity{{flex-basis:100%}}.source-meta{{gap:8px 10px}}.source-settings button,#source-workflow button{{width:100%;min-height:44px}}.admin-navigation a{{flex:1 1 125px;justify-content:center;text-align:center}}h2{{font-size:1.2rem}}#release-history section{{padding:10px}}}}
.error{{border:1px solid #bd4d4d;border-radius:8px;padding:12px;color:inherit;background:#bd4d4d22;overflow-wrap:anywhere}}
.busy{{display:flex;align-items:center;gap:10px}}
.busy::before{{content:"";width:14px;height:14px;flex-shrink:0;border:2px solid #888;border-top-color:#6abf78;border-radius:50%;animation:spin .85s linear infinite}}
@keyframes spin{{to{{transform:rotate(360deg)}}}}
@media(prefers-reduced-motion:reduce){{.busy::before{{animation:none}}button{{transition:none}}}}
.note{{opacity:.85}}a{{color:inherit}}
#certificate-review,#release-picker,#release-history,#source-discovery{{scroll-margin-top:12px}}
#certificate-review code{{display:block;overflow-wrap:anywhere;white-space:normal;user-select:all}}
#certificate-review .trust-review{{border:1px solid var(--border, #777);padding:12px;border-radius:8px;margin:12px 0}}
</style><body data-select-message="{escape(t("Select at least one APK"), quote=True)}" data-inspect-message="{escape(t("Checking selected APKs…"), quote=True)}" data-find-message="{escape(t("Searching GitHub…"), quote=True)}" data-save-message="{escape(t("Processing…"), quote=True)}" data-wait-message="{escape(t("Please wait for the operation to finish. Do not submit the form again."), quote=True)}" data-discovery-error="{escape(t("Could not load discovery result. Check the source list before retrying."), quote=True)}"><main><header><h1>F-Droid Updater</h1><nav aria-label="{t("Language")}"><a href="/admin/?lang=ru" lang="ru" aria-current="{str(LANG.get() == "ru").lower()}">Русский</a> · <a href="/admin/?lang=en" lang="en" aria-current="{str(LANG.get() == "en").lower()}">English</a></nav>{"" if self.isolated else f'<a href="/">{t("Public repository")}</a>'}</header>
<p>{t("Administration")}</p>
<nav class="admin-navigation" aria-label="{t("Administration navigation")}">
<a href="#repository-status">{t("Repository status")}</a>
<a href="#repository-settings">{t("Repository settings")}</a>
<a href="#source-workflow">{t("Applications and sources")}</a>
</nav>
<section id="repository-status"><h2>{t("Repository status")}</h2><p>{escape(t(status))}</p>
{controls}</section>
<section id="repository-settings"><h2>{t("Repository settings")}</h2><p role="status">{escape(error(message))}</p>
<form action="/admin/settings" method="post">
<input type="hidden" name="csrf" value="{self.csrf}">
<fieldset{disabled} style="border:0;padding:0;margin:0">
<label for="url">{t("Public HTTPS server URL")}</label><input id="url" name="url" type="url" required{url_locked} maxlength="2048" placeholder="https://fdroid.example.org" value="{server_url}" aria-describedby="url-help">
<p class="note" id="url-help">{t("Enter the HTTPS address of your site. The repository path is added automatically. Existing full repository URLs are also accepted.")}</p>
<p class="note">{t("Repository URL")}: <output id="repository-url" for="url">{e("url") if values["url"] else "—"}</output></p>
{url_confirmation}
<label for="name">{t("Name")}</label><input id="name" name="name" required maxlength="100" value="{e("name")}">
<label for="description">{t("Description")}</label><textarea id="description" name="description" required maxlength="1000" rows="3" aria-describedby="description-help">{e("description")}</textarea>
<p class="note" id="description-help">{t("This description is shared across interface languages and is displayed as entered.")}</p>
<label for="interval">{t("Update interval (seconds)")}</label><input id="interval" name="interval" type="number" min="300" max="604800" required value="{e("interval")}">
<button type="submit">{t("Save settings")}</button></fieldset></form>{self.icon_panel()}</section>
<div id="source-workflow" data-wizard="{str(bool(wizard)).lower()}">{wizard or self.source_panel(apps, self.identity_exists())}</div>
<footer><p><a href="{source}">{t("Source code (GPL-3.0-only)")}</a> · <a href="https://github.com/NyxorLabs/F-Droid-Updater/releases">{t("Release source materials and licenses")}</a></p></footer></main><script>{ADMIN_SCRIPT}</script></body></html>"""

    def release_history(self, repo, page, releases):
        rows = []
        def select_form(tag):
            return (f'<form action="/admin/discover" method="post"><input type="hidden" name="csrf" value="{self.csrf}">'
                    f'<input type="hidden" name="repository" value="{escape(repo, quote=True)}">'
                    f'<input type="hidden" name="tag" value="{escape(tag, quote=True)}">'
                    f'<button>{t("Find APKs")}</button></form>')
        for item in releases:
            tag = item.get("tag_name")
            if (item.get("draft") is not False or type(item.get("prerelease")) is not bool
                    or not valid_release_tag(tag)):
                continue
            date = str(item.get("published_at") or "")[:10]
            files = item.get("assets", [])
            count = sum(isinstance(a, dict) and isinstance(a.get("name"), str)
                        and a["name"].endswith(".apk") for a in files) if isinstance(files, list) else 0
            kind = t("Pre-release" if item["prerelease"] else "Stable release")
            rows.append(f'<section><strong>{escape(tag)}</strong> · {kind} · {escape(date)}'
                        f'<p>{t("APK count")}: {count}</p>{select_form(tag) if count else ""}</section>')
        def page_form(number, label):
            return (f'<form action="/admin/discover" method="post"><input type="hidden" name="csrf" value="{self.csrf}">'
                    f'<input type="hidden" name="repository" value="{escape(repo, quote=True)}">'
                    f'<input type="hidden" name="page" value="{number}"><button>{t(label)}</button></form>')
        return (f'<section id="release-history"><h2>{escape(repo)} · {t("Release history")}</h2>'
                f'<p>{t("Page")} {page}</p>'
                + ("".join(rows) if rows else f'<p>{t("No published releases on this page.")}</p>')
                + (page_form(page - 1, "Previous page") if page > 1 else "")
                + (page_form(page + 1, "Next page") if len(releases) == 20 and page < 10000 else "")
                + f'<p><a href="/admin/#source-workflow">{t("Cancel")}</a></p></section>')

    def release_picker(self, ticket, assets, selected=(), keep=3, problem="", channel="stable"):
        repo = assets[0].repository
        options = "".join(
            f'<label class="apk-choice"><input type="checkbox" name="asset" value="{a.id}"'
            f'{" checked" if a.id in selected else ""}>'
            f'<span>{escape(a.name)}<small>{a.size / 1048576:.1f} {t("MiB")}</small></span></label>' for a in assets)
        alert = f'<p class="error" role="alert">{escape(problem)}</p>' if problem else ""
        return (f'<section id="release-picker"><h2>{escape(repo)} · {escape(assets[0].tag)}</h2>{alert}'
                f'<p>{t("Select APKs. Variants of one package must have distinct Android versionCodes and the same signer.")}</p>'
                f'<p class="note">{t("If the architectures share a versionCode, select one APK or a universal APK if available.")}</p>'
                '<form action="/admin/discover/add" method="post">'
                f'<input type="hidden" name="csrf" value="{self.csrf}">'
                f'<input type="hidden" name="ticket" value="{ticket}">{options}'
                f'<input type="hidden" name="release_channel" value="{channel}">'
                f'<p>{t("Update channel")}: <strong>{self.channel_label(channel)}</strong></p>'
                f'<p class="note">{t("Fixed release follows the selected tag. Automatic channels follow new releases; published APKs are never downgraded.")}</p>'
                f'<label>{t("Versions to retain")}<input name="keep_versions" type="number" min="1" max="100" value="{keep}" required></label>'
                f'<p>{t("Inspect the selected APKs first. No source will be saved until you confirm the certificates.")}</p><button>{t("Check APKs")}</button></form>'
                f'<p><a href="/admin/#source-workflow">{t("Cancel")}</a></p></section>')

    def certificate_review(self, ticket, review, problem="", submitted=()):
        _, candidates, evidence, _, _ = review
        defaults = [pattern for app in candidates for pattern in app.patterns]
        filters = iter(submitted if len(submitted) == len(defaults)
                       and all(len(value) <= 256 for value in submitted) else defaults)
        alert = f'<p class="error" role="alert">{escape(problem)}</p>' if problem else ""
        sections = []
        for app in candidates:
            details = []
            for name, tag, info, digest in evidence:
                if info.package != app.id:
                    continue
                pattern = next(filters)
                warning = (f'<p class="note">{t("Exact filename filter: a future release may use a different name. Review or edit the filter.")}</p>'
                           if app.release_channel != "fixed" and pattern == re.escape(name) else "")
                details.append(
                    f'<div><strong>{escape(name)}</strong><p>{t("Release tag")}: {escape(tag)} · '
                    f'{t("APK version")}: {escape(info.version_name)} · versionCode: {info.version_code}</p>'
                    f'<p>{t("APK SHA-256")}: <code>{escape(digest)}</code></p>'
                    f'<label>{t("APK filename filter (regular expression)")}'
                    f'<input name="filter" value="{escape(pattern, quote=True)}" required maxlength="256" '
                    'autocomplete="off" autocapitalize="off" spellcheck="false"></label>'
                    + warning + '</div>')
            sections.append(
                f'<div class="trust-review"><h3>{escape(app.id)}</h3>'
                f'<p>{t("GitHub repository")}: {escape(app.repository)} · '
                f'{t("Update channel")}: {self.channel_label(app.release_channel)} · '
                f'{t("Versions to retain")}: {app.keep_versions}</p>'
                + "".join(details) +
                f'<p>{t("APK signature verified")}</p>'
                f'<p>{t("Observed Android certificate SHA-256")}: '
                f'<code>{escape(app.signer_sha256)}</code></p>'
                f'<label>{t("Expected certificate SHA-256 from a trusted source")} ({escape(app.id)})'
                '<input type="text" name="fingerprint" required maxlength="95" '
                'autocomplete="off" autocapitalize="off" spellcheck="false"></label></div>')
        return (f'<section id="certificate-review"><h2>{t("Confirm APK certificates")}</h2>{alert}'
                f'<p>{t("A valid APK signature does not establish developer identity. Obtain the expected fingerprint independently; do not simply copy the observed value.")}</p>'
                f'<p>{t("Each filename filter must match only its inspected APK in this release. Future filename changes may require editing the filter.")}</p>'
                '<form action="/admin/discover/confirm" method="post">'
                f'<input type="hidden" name="csrf" value="{self.csrf}">'
                f'<input type="hidden" name="ticket" value="{escape(ticket, quote=True)}">'
                + "".join(sections) +
                f'<label><input type="checkbox" style="width:auto" name="confirm" value="yes" required> '
                f'{t("I independently checked every certificate fingerprint and trust these sources.")}</label>'
                f'<button>{t("Add application")}</button></form>'
                f'<p>{t("Review expires after 15 minutes. Only filters matching the inspected APKs may be changed.")}</p>'
                f'<p><a href="/admin/#source-workflow">{t("Cancel")}</a></p></section>')

    def discover(self, start, path, form):
        # Serialize network inspection without holding the settings lock.
        if not self.discovery_lock.acquire(blocking=False):
            return self.respond(start, "409 Conflict", "Another inspection is running")
        record = None
        review = None
        selected = set()
        keep = 3
        channel = "stable"
        try:
            with self.lock:
                if self.identity_exists() and self.worker is None:
                    return self.respond(start, "409 Conflict", "Managed worker unavailable")
                current, apps = self.read(), self.sources.read()
            if path == "/admin/discover":
                repo = normalize_repository(form["repository"][0])
                channel = form.get("release_channel", ["stable"])[0]
                if channel not in RELEASE_CHANNELS:
                    raise ConfigError("Invalid release channel")
                if "page" in form or channel == "fixed":
                    page = form.get("page", ["1"])[0]
                    if not re.fullmatch(r"[0-9]{1,5}", page) or not 1 <= int(page) <= 10000:
                        raise ConfigError("Invalid release page")
                    releases = self.github.releases(repo, int(page))
                    wizard = self.release_history(repo, int(page), releases)
                    return self.respond(start, "200 OK", self.page(current, apps=apps, wizard=wizard))
                tag = form["tag"][0] if "tag" in form else None
                if tag is not None:
                    channel = "fixed"
                    validate_release_policy(channel, tag)
                    assets = self.github.list_apks(repo, tag)
                elif channel == "stable":
                    assets = self.github.list_apks(repo)
                else:
                    assets = self.github.list_apks(repo, channel=channel)
                ticket = secrets.token_urlsafe(24)
                now = time.monotonic()
                self.discovery = {k: v for k, v in self.discovery.items() if now - v[0] < 900}
                if len(self.discovery) >= 8:
                    self.discovery.pop(next(iter(self.discovery)))
                self.discovery[ticket] = (now, assets, channel)
                wizard = self.release_picker(ticket, assets, channel=channel)
                return self.respond(start, "200 OK", self.page(current, apps=apps, wizard=wizard))
            if path == "/admin/discover/confirm":
                ticket = form["ticket"][0]
                review = self.reviews.get(ticket)
                if not review or time.monotonic() - review[0] >= 900:
                    self.reviews.pop(ticket, None)
                    review = None
                    raise ConfigError("Certificate review expired; inspect APKs again")
                _, new, evidence, update_policy, names = review
                fingerprints = form.get("fingerprint", [])
                if form.get("confirm") != ["yes"] or len(fingerprints) != len(new):
                    raise ConfigError("Confirm every certificate before saving")
                for app, value in zip(new, fingerprints):
                    # Accept the usual colon-delimited or plain SHA-256 form.
                    value = value.strip()
                    if not re.fullmatch(r"(?:[0-9a-fA-F]{64}|(?:[0-9a-fA-F]{2}:){31}[0-9a-fA-F]{2})", value):
                        raise ConfigError("Expected certificate must be a SHA-256 fingerprint")
                    if not hmac.compare_digest(value.replace(":", "").lower(), app.signer_sha256):
                        raise ConfigError("Certificate fingerprint does not match the inspected APK")
                new = review_patterns(new, evidence, names, form.get("filter", []))
                with self.lock:
                    if self.identity_exists() and self.worker is None:
                        return self.respond(start, "409 Conflict", "Managed worker unavailable")
                    # Do not silently duplicate a slot when rediscovering an
                    # existing app with an improved filename rule.
                    check_existing_filters(self.sources.read(), new, names)
                    self.sources.add_discovered(new, update_policy=update_policy)
                    self.reviews.pop(ticket, None)
                    self.notify_worker()
                return self.respond(start, "303 See Other", "", extra=[("Location", "/admin/")])
            record = self.discovery.get(form["ticket"][0])
            if not record or time.monotonic() - record[0] >= 900:
                raise ConfigError("Release selection expired; search again")
            channel = record[2]
            if form.get("release_channel", [channel])[0] != channel:
                raise ConfigError("Update channel changed; select APKs again")
            tag = record[1][0].tag if channel == "fixed" else ""
            validate_release_policy(channel, tag)
            raw_ids = form.get("asset", [])
            if not raw_ids:
                raise ConfigError("Select at least one APK")
            if any(not re.fullmatch(r"[0-9]{1,20}", item) for item in raw_ids):
                raise ConfigError("Invalid asset selection")
            selected = {int(item) for item in raw_ids}
            raw_keep = form["keep_versions"][0]
            if not re.fullmatch(r"[0-9]{1,3}", raw_keep) or not 1 <= int(raw_keep) <= 100:
                raise ConfigError("Invalid version retention")
            keep = int(raw_keep)
            evidence = []
            new = inspect_selected(self.github, record[1], selected, self.work, keep, evidence=evidence)
            new = tuple(replace(app, release_channel=channel, release_tag=tag) for app in new)
            if (not new or len(evidence) != len(selected)
                    or {item[2].package for item in evidence} != {app.id for app in new}):
                raise ConfigError("Incomplete certificate inspection")
            now = time.monotonic()
            self.reviews = {k: v for k, v in self.reviews.items() if now - v[0] < 900}
            if len(self.reviews) >= 8:
                self.reviews.pop(next(iter(self.reviews)))
            ticket = secrets.token_urlsafe(24)
            review = (now, new, tuple(evidence), "release_channel" in form or channel == "fixed",
                      tuple(asset.name for asset in record[1]))
            self.reviews[ticket] = review
            self.discovery.pop(form["ticket"][0], None)
            wizard = self.certificate_review(ticket, review)
            return self.respond(start, "200 OK", self.page(current, apps=apps, wizard=wizard))
        except (ValueError, RepositoryError, TransferError, VerificationError) as exc:
            with self.lock:
                current, apps = self.read(), self.sources.read()
            if path == "/admin/discover/confirm" and review:
                wizard = self.certificate_review(form["ticket"][0], review, error(str(exc)), form.get("filter", []))
                return self.respond(start, "400 Bad Request", self.page(current, apps=apps, wizard=wizard))
            if path == "/admin/discover/add" and record:
                problem = error(str(exc))
                if isinstance(exc, VariantConflict):
                    problem += f" ({exc.package}; versionCode={exc.code}: {exc.first}, {exc.second}). "
                    problem += t("If the architectures share a versionCode, select one APK or a universal APK if available.")
                ticket = form["ticket"][0]
                self.discovery[ticket] = (time.monotonic(), record[1], record[2])
                wizard = self.release_picker(ticket, record[1], selected, keep, problem, channel=channel)
                return self.respond(start, "400 Bad Request", self.page(current, apps=apps, wizard=wizard))
            if path == "/admin/discover":
                wizard = self.discovery_form(form["repository"][0],
                                             channel if channel in RELEASE_CHANNELS else "stable", error(str(exc)))
                return self.respond(start, "400 Bad Request", self.page(current, apps=apps, wizard=wizard))
            return self.respond(start, "400 Bad Request", self.page(current, str(exc), apps))
        except OSError:
            return self.respond(start, "503 Service Unavailable", "Inspection storage unavailable")
        finally:
            self.discovery_lock.release()

    def notify_worker(self):
        if self.worker and self.worker.enabled():
            self.worker.wake.set()

    def status_content(self):
        if self.worker is None:
            return ""
        active = self.worker.enabled()
        report = self.worker.status()
        status = escape(t(str(report.get("status", "waiting" if active else "not started"))))
        message = escape(error(str(report.get("error", ""))))
        publication = escape(t(str(report.get("publication", "not attempted"))))
        phase = escape(t(str(report.get("phase", "")))) if report.get("status") == "running" else ""
        cleanup = escape(str(report.get("pruned_snapshots", 0)))
        warning = escape(error(str(report.get("cleanup_warning", ""))))
        items = []
        for name, value in report.get("applications", {}).items():
            item = f'<li>{escape(name)}: {escape(t(str(value.get("status", ""))))} '
            item += escape(error(str(value.get("error", ""))))
            if value.get("status") == "failed" and type(value.get("retained_versions")) is int:
                item += f'<div>{t("Previously published APKs retained")}: {value["retained_versions"]}</div>'
            if value.get("asset"):
                item += f'<div>{escape(str(value["asset"]))} ({escape(str(value.get("slot", "")))}/{escape(str(value.get("slots", "")))})</div>'
            total, received = value.get("total"), value.get("received")
            if type(total) is int and type(received) is int and 0 <= received <= total and total > 0:
                item += (f'<progress value="{received}" max="{total}" style="width:100%"></progress>'
                         f'<div>{received / 1048576:.1f} / {total / 1048576:.1f} {t("MiB")} ({received * 100 / total:.0f}%)</div>')
            if value.get("variants"):
                item += "<ul>" + "".join(f'<li>{escape(str(v.get("asset", "")))}: {escape(t(str(v.get("status", ""))))}</li>'
                                        for v in value["variants"]) + "</ul>"
            items.append(item + "</li>")
        address_status = ""
        published = report.get("published_url")
        configured = self.read()
        if isinstance(published, str) and configured:
            address_status = f'<p>{t("Published repository URL")}: {escape(published)}</p>'
            if published != configured["url"]:
                address_status += f'<p class="note">{t("Address change pending; the previous signed repository remains published until the new index is ready.")}</p>'
        try:
            published_icon = report.get("published_icon_sha256")
            if published_icon and published_icon != hashlib.sha256(icon_bytes(self.directory)).hexdigest():
                address_status += f'<p class="note">{t("Repository icon change pending publication.")}</p>'
        except (OSError, RepositoryError):
            pass
        return (f'<p>{t("Update status")}: {status} · {t("Publication")}: {publication}</p>'
                + address_status
                + (f'<p>{t("Current stage")}: {phase}</p>' if phase else "")
                + f'<p>{message}</p><p>{t("Snapshots cleaned")}: {cleanup} {warning}</p><ul>{"".join(items)}</ul>')

    def update_panel(self):
        if self.worker is None:
            return ""
        label = "Check updates now" if self.worker.enabled() else "Start automatic updates"
        return (f'<div id="live-update-status" aria-live="polite">{self.status_content()}</div>'
                '<form method="post" action="/admin/update">'
                f'<input type="hidden" name="csrf" value="{self.csrf}">'
                f'<button type="submit">{t(label)}</button></form>'
                f'<p class="note">{t("Status updates automatically.")}</p>')

    def identity_exists(self):
        path = self.bootstrap / "initialized"
        return path.exists() or path.is_symlink() or bool(self.worker and self.worker.enabled())

    def __call__(self, environ, start):
        lang, selected = language(environ)
        token = LANG.set(lang)
        def localized_start(status, headers):
            headers = list(headers)
            headers.append(("Content-Language", lang))
            if selected and status.startswith("200"):
                headers.append(("Set-Cookie", f"fdroid_admin_lang={lang}; Path=/admin/; Max-Age=31536000; SameSite=Strict; HttpOnly"))
            return start(status, headers)
        try:
            return self._request(environ, localized_start)
        finally:
            LANG.reset(token)

    def _request(self, environ, start):
        path, method = environ.get("PATH_INFO", ""), environ.get("REQUEST_METHOD", "")
        if path == "/health" and method == "GET":
            return self.respond(start, "200 OK", "ok\n", "text/plain; charset=utf-8")
        if path not in ("/admin/", "/admin/status", "/admin/settings", "/admin/icon.png", "/admin/icon/upload", "/admin/icon/reset", "/admin/sources/save", "/admin/sources/delete", "/admin/sources/toggle", "/admin/sources/remove", "/admin/sources/restore", "/admin/sources/variant", "/admin/discover", "/admin/discover/add", "/admin/discover/confirm", "/admin/update"):
            return self.respond(start, "404 Not Found", "Not found", "text/plain; charset=utf-8")
        authenticated, retry_after = self.authenticate(environ)
        if retry_after is not None:
            return self.respond(start, "429 Too Many Requests", "Try again later",
                                "text/plain; charset=utf-8", [("Retry-After", str(retry_after))])
        if not authenticated:
            return self.respond(start, "401 Unauthorized", "Authentication required",
                                "text/plain; charset=utf-8",
                                [("WWW-Authenticate", 'Basic realm="F-Droid Updater", charset="UTF-8"')])
        if path == "/admin/icon.png":
            if method != "GET":
                return self.respond(start, "405 Method Not Allowed", "Method not allowed", extra=[("Allow", "GET")])
            try:
                return self.respond(start, "200 OK", icon_bytes(self.directory), "image/png")
            except (OSError, RepositoryError):
                return self.respond(start, "503 Service Unavailable", "Invalid stored repository icon")
        if path == "/admin/icon/upload" and method == "POST":
            return self.upload_icon(environ, start)
        if path == "/admin/status":
            if method != "GET":
                return self.respond(start, "405 Method Not Allowed", "Method not allowed", extra=[("Allow", "GET")])
            return self.respond(start, "200 OK", self.status_content())
        if path == "/admin/" and method == "GET":
            with self.lock:
                try:
                    current = self.read()
                    apps = self.sources.read()
                except (ValueError, OSError, RepositoryError):
                    return self.respond(start, "503 Service Unavailable",
                                        "Invalid persisted settings; recover without overwriting them.")
            return self.respond(start, "200 OK", self.page(current, apps=apps))
        if path == "/admin/" or method != "POST":
            return self.respond(start, "405 Method Not Allowed", "Method not allowed",
                                extra=[("Allow", "GET" if path == "/admin/" else "POST")])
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
                            max_num_fields=24 if path == "/admin/discover/confirm" else 16,
                            encoding="utf-8", errors="strict")
            expected = (set(FIELDS) | ({"confirm_url"} & set(form)) if path == "/admin/settings" else
                        (set(SOURCE_FIELDS) - ({"asset_pattern"} if "asset_pattern" not in form and form.get("original", [""])[0] else set())) | {"original"} | (set(POLICY_FIELDS) & set(form)) if path == "/admin/sources/save" else
                        {"repository"} | ({"page", "tag", "release_channel"} & set(form)) if path == "/admin/discover" else
                        {"ticket", "keep_versions"} | ({"asset", "release_channel"} & set(form)) if path == "/admin/discover/add" else
                        {"ticket"} | ({"fingerprint", "confirm", "filter"} & set(form)) if path == "/admin/discover/confirm" else
                        {"id", "slot", "action"} | ({"pattern", "confirm"} & set(form)) if path == "/admin/sources/variant" else
                        set() if path in ("/admin/update", "/admin/icon/reset") else {"id", "confirm"} if path == "/admin/sources/remove" else {"id"})
            if set(form) != expected | {"csrf"} or any(len(v) != 1 for k, v in form.items() if k not in ("asset", "fingerprint", "filter")):
                raise ValueError()
            if path == "/admin/discover" and len({"page", "tag", "release_channel"} & set(form)) > 1:
                raise ValueError()
            if len(form.get("fingerprint", [])) > 8 or len(form.get("filter", [])) > 8:
                raise ValueError()
            if "asset" in form and (len(form["asset"]) > 8 or len(set(form["asset"])) != len(form["asset"])):
                raise ValueError()
        except (ValueError, UnicodeError):
            return self.respond(start, "400 Bad Request", "Invalid form")
        if not hmac.compare_digest(form["csrf"][0].encode("utf-8"), self.csrf.encode("ascii")):
            return self.respond(start, "403 Forbidden", "Invalid form token")
        if path in ("/admin/discover", "/admin/discover/add", "/admin/discover/confirm"):
            return self.discover(start, path, form)
        with self.lock:
            try:
                current = self.read()
                apps = self.sources.read()
            except (ValueError, OSError, RepositoryError):
                return self.respond(start, "503 Service Unavailable", "Invalid persisted settings")
            if path == "/admin/update":
                if self.worker is None:
                    return self.respond(start, "503 Service Unavailable", "Update worker unavailable")
                try:
                    self.worker.request()
                except (ValueError, RepositoryError) as exc:
                    return self.respond(start, "400 Bad Request", self.page(current, str(exc), apps))
                except OSError:
                    return self.respond(start, "503 Service Unavailable", "Cannot start update worker")
                return self.respond(start, "303 See Other", "", extra=[("Location", "/admin/")])
            locked = self.identity_exists()
            if locked and (self.worker is None or path == "/admin/sources/delete"):
                return self.respond(start, "409 Conflict", self.page(current, "Existing identity must not be reinitialized. Pause published sources instead.", apps))
            try:
                if path == "/admin/settings":
                    submitted = {k: form[k][0] for k in FIELDS}
                    # Preserve a previously stored full URL exactly when unchanged,
                    # including installations created before this form was introduced.
                    if current is None or submitted["url"].strip() != current["url"]:
                        submitted["url"] = public_repository_url(submitted["url"])
                    candidate = settings(submitted)
                    if "confirm_url" in form and form["confirm_url"] != ["yes"]:
                        raise ConfigError("Invalid form")
                    if locked and (current is None or current["url"] != candidate["url"]):
                        if form.get("confirm_url") != ["yes"]:
                            raise ConfigError("Confirm repository address change")
                    atomic_json(self.path, candidate)
                elif path == "/admin/icon/reset":
                    reset_icon(self.directory)
                elif path == "/admin/sources/save":
                    self.sources.save(form["original"][0], {k: form[k][0] for k in (*SOURCE_FIELDS, *POLICY_FIELDS) if k in form}, locked=locked)
                elif path == "/admin/sources/variant":
                    action = form["action"][0]
                    slot = form["slot"][0]
                    fields = {"id", "slot", "action", "csrf"}
                    if action == "save":
                        fields.add("pattern")
                    elif action == "remove":
                        fields.add("confirm")
                    if set(form) != fields or not re.fullmatch(r"[1-8]", slot):
                        raise ConfigError("Invalid APK variant action")
                    self.sources.manage_variant(form["id"][0], int(slot), action,
                                                pattern=form.get("pattern", [None])[0],
                                                confirm=form.get("confirm") == ["yes"])
                elif path == "/admin/sources/toggle":
                    self.sources.toggle(form["id"][0])
                elif path == "/admin/sources/remove":
                    if not locked or form["confirm"][0] != "yes":
                        raise ConfigError("Confirm removal from the published repository")
                    self.sources.set_removed(form["id"][0], True)
                elif path == "/admin/sources/restore":
                    self.sources.set_removed(form["id"][0], False)
                else:
                    self.sources.delete(form["id"][0])
                self.notify_worker()
            except (ValueError, RepositoryError) as exc:
                return self.respond(start, "400 Bad Request", self.page(current, str(exc), apps))
            except OSError:
                return self.respond(start, "503 Service Unavailable", "Settings could not be saved")
        return self.respond(start, "303 See Other", "", extra=[("Location", "/admin/")])


def run_admin(config_dir, bootstrap):
    from waitress import serve
    admin = Admin(config_dir, bootstrap, os.environ.get("FDROID_ADMIN_USER", "admin"),
                  os.environ.get("FDROID_ADMIN_PASSWORD", ""))
    serve(admin, host="0.0.0.0", port=8081, threads=4, channel_timeout=30,
          max_request_body_size=MAX_ICON_FORM, expose_tracebacks=False)
