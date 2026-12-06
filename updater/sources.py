"""Persistent application sources shared by the admin UI and update engine."""
from dataclasses import asdict, replace
import json
from pathlib import Path
import re

from .apk import atomic_json
from .config import ConfigError, parse_config
from .upstream import required

SOURCE_FIELDS = ("id", "repository", "asset_pattern", "keep_versions", "signer_sha256", "gpg_fingerprint")
POLICY_FIELDS = ("release_channel", "release_tag")
MAX_SOURCES = 200
MAX_CONFIG = 256 * 1024


def normalize_repository(value):
    value = value.strip()
    match = re.fullmatch(r"https://github\.com/([A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9][A-Za-z0-9_.-]*)(?:/releases(?:/latest)?|/)?", value)
    if match:
        value = match[1]
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9][A-Za-z0-9_.-]*", value):
        raise ConfigError("Enter a GitHub repository URL")
    return value


def source_from_form(values):
    if not set(SOURCE_FIELDS) <= set(values) or set(values) - set(SOURCE_FIELDS) - set(POLICY_FIELDS):
        raise ConfigError("Unexpected source fields")
    if any(not isinstance(value, str) for value in values.values()):
        raise ConfigError("Invalid source field")
    source = {key: value.strip() for key, value in values.items()}
    source["repository"] = normalize_repository(source["repository"])
    if not re.fullmatch(r"[0-9]{1,3}", source["keep_versions"]):
        raise ConfigError("Keep versions must be an integer from 1 to 100")
    source["keep_versions"] = int(source["keep_versions"])
    source["signer_sha256"] = source["signer_sha256"].replace(":", "").lower() or None
    source["gpg_fingerprint"] = source["gpg_fingerprint"].replace(" ", "").upper() or None
    # A tag may remain in the edit form after switching back to an automatic channel.
    if source.get("release_channel", "stable") != "fixed":
        source["release_tag"] = ""
    app = parse_config({"apps": [source]})[0]
    if not app.signer_sha256:
        raise ConfigError("Independently verified Android signer SHA-256 is required")
    if required(app) and not app.gpg_fingerprint:
        raise ConfigError("Trusted GPG fingerprint is required for this source")
    return app


class Sources:
    def __init__(self, directory):
        self.path = Path(directory) / "apps.yml"

    def read(self):
        if self.path.is_symlink():
            raise ConfigError("Unsafe application configuration")
        if not self.path.exists():
            return ()
        if not self.path.is_file() or self.path.stat().st_size > MAX_CONFIG:
            raise ConfigError("Invalid application configuration file")
        try:
            # JSON is a YAML subset, so the existing updater can load this file.
            return parse_config(json.loads(self.path.read_text(encoding="utf-8")), allow_empty=True)
        except (ValueError, UnicodeError, OSError) as exc:
            raise ConfigError("Cannot read application configuration") from exc

    def write(self, apps):
        if len(apps) > MAX_SOURCES:
            raise ConfigError("Too many configured sources")
        payload = {"apps": [asdict(app) for app in apps]}
        parse_config(payload, allow_empty=True)
        if len(json.dumps(payload).encode()) > MAX_CONFIG:
            raise ConfigError("Application configuration is too large")
        atomic_json(self.path, payload)

    def save(self, original, values, *, locked=False):
        apps = list(self.read())
        if original:
            matches = [i for i, old in enumerate(apps) if old.id == original]
            if len(matches) != 1:
                raise ConfigError("Source no longer exists")
            previous = apps[matches[0]]
            # Existing settings forms omit the filter, so saving an older
            # page cannot undo a separately saved variant filter.
            app = source_from_form({"asset_pattern": previous.asset_pattern, **values})
            if locked and (app.id != previous.id or app.signer_sha256 != previous.signer_sha256):
                raise ConfigError("Published package ID and signing certificate cannot be changed")
            policy = {} if "release_channel" in values else {
                "release_channel": previous.release_channel, "release_tag": previous.release_tag}
            apps[matches[0]] = replace(app, enabled=previous.enabled, extra_patterns=previous.extra_patterns,
                                       removed=previous.removed, paused_variants=previous.paused_variants,
                                       removed_variants=previous.removed_variants, **policy)
        else:
            apps.append(source_from_form(values))
        self.write(apps)

    def add_discovered(self, new, *, update_policy=False):
        apps = list(self.read())
        for incoming in new:
            matches = [i for i, old in enumerate(apps) if old.id == incoming.id]
            if not matches:
                apps.append(incoming)
                continue
            index = matches[0]
            previous = apps[index]
            if (previous.signer_sha256 != incoming.signer_sha256
                    or previous.repository.lower() != incoming.repository.lower()):
                raise ConfigError("Existing APK variants require the same repository and Android signer")
            # Slot order is permanent: existing variant history must not move.
            additions = tuple(p for p in incoming.patterns if p not in previous.patterns)
            policy = {"release_channel": incoming.release_channel, "release_tag": incoming.release_tag} if update_policy else {}
            apps[index] = replace(previous, extra_patterns=(*previous.extra_patterns, *additions), **policy)
        self.write(apps)

    def manage_variant(self, app_id, slot, action, *, pattern=None, confirm=False):
        apps = list(self.read())
        index = next((i for i, app in enumerate(apps) if app.id == app_id), None)
        if index is None:
            raise ConfigError("Source no longer exists")
        app = apps[index]
        if type(slot) is not int or not 1 <= slot <= len(app.patterns):
            raise ConfigError("APK variant no longer exists")
        if app.removed:
            raise ConfigError("Restore the removed source first")
        state = app.variant_state(slot - 1)
        if action == "save":
            if not isinstance(pattern, str) or not 1 <= len(pattern) <= 256:
                raise ConfigError("APK filename filter must contain 1 to 256 characters")
            patterns = list(app.patterns)
            patterns[slot - 1] = pattern
            candidate = replace(app, asset_pattern=patterns[0], extra_patterns=tuple(patterns[1:]))
        else:
            transitions = {"pause": ("enabled", "paused"), "resume": ("paused", "enabled"),
                           "remove": (("enabled", "paused"), "removed"), "restore": ("removed", "enabled")}
            if action not in transitions:
                raise ConfigError("Invalid APK variant action")
            previous, target = transitions[action]
            if isinstance(previous, str):
                previous = (previous,)
            if state not in previous and state != target:
                raise ConfigError("APK variant state changed; reload the source")
            if action == "remove" and not confirm:
                raise ConfigError("Confirm removal of this APK variant")
            paused, removed = set(app.paused_variants), set(app.removed_variants)
            paused.discard(slot)
            removed.discard(slot)
            if target == "paused":
                paused.add(slot)
            elif target == "removed":
                removed.add(slot)
            candidate = replace(app, paused_variants=tuple(sorted(paused)),
                                removed_variants=tuple(sorted(removed)))
        apps[index] = candidate
        self.write(apps)

    def set_removed(self, app_id, removed):
        apps = self.read()
        if not any(app.id == app_id for app in apps):
            raise ConfigError("Source no longer exists")
        self.write([replace(app, removed=removed, enabled=not removed)
                    if app.id == app_id else app for app in apps])

    def toggle(self, app_id):
        apps = self.read()
        if not any(app.id == app_id for app in apps):
            raise ConfigError("Source no longer exists")
        if any(app.id == app_id and app.removed for app in apps):
            raise ConfigError("Restore the removed source first")
        self.write([replace(app, enabled=not app.enabled) if app.id == app_id else app for app in apps])

    def delete(self, app_id):
        apps = self.read()
        if not any(app.id == app_id for app in apps):
            raise ConfigError("Source no longer exists")
        self.write([app for app in apps if app.id != app_id])
