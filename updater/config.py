"""Strict parsing of the user-owned application configuration."""
from dataclasses import dataclass, replace
from pathlib import Path
import re

import yaml


RELEASE_CHANNELS = ("stable", "prerelease", "all", "fixed")
TAG_PATTERN = r"[A-Za-z0-9][A-Za-z0-9_.+/-]{0,127}"


def valid_release_tag(tag):
    """Accept the supported ASCII subset of Git tag names, including namespaces.

    A tag is an opaque identifier, never a local filesystem path. Reject
    empty or dot-prefixed components, Git-invalid ref syntax and URL escapes
    before encoding the entire tag as a single URL path parameter.
    """
    if not isinstance(tag, str) or not re.fullmatch(TAG_PATTERN, tag):
        return False
    if ".." in tag or tag.endswith("."):
        return False
    return all(part and not part.startswith(".") and not part.endswith(".lock")
               for part in tag.split("/"))


class ConfigError(ValueError):
    """Invalid configuration."""


@dataclass(frozen=True)
class App:
    id: str
    repository: str
    asset_pattern: str
    keep_versions: int
    signer_sha256: str | None = None
    gpg_fingerprint: str | None = None
    enabled: bool = True
    extra_patterns: tuple[str, ...] = ()
    removed: bool = False
    release_channel: str = "stable"
    release_tag: str = ""
    # Permanent one-based slot numbers; never compact or reuse a slot's
    # published filename and versionCode history when removing a variant.
    paused_variants: tuple[int, ...] = ()
    removed_variants: tuple[int, ...] = ()

    def variant_state(self, slot):
        if slot + 1 in self.removed_variants:
            return "removed"
        if slot + 1 in self.paused_variants:
            return "paused"
        return "enabled"

    @property
    def patterns(self):
        return (self.asset_pattern, *self.extra_patterns)


def load_config(path: Path) -> tuple[App, ...]:
    try:
        with path.open(encoding="utf-8") as handle:
            data = yaml.safe_load(handle)
    except (OSError, UnicodeError, yaml.YAMLError) as exc:
        raise ConfigError("Cannot read configuration") from exc
    return parse_config(data)


def parse_config(data, *, allow_empty=False) -> tuple[App, ...]:
    """Validate managed and file-based configuration with the same rules."""
    if not isinstance(data, dict) or set(data) != {"apps"}:
        raise ConfigError("Expected a mapping containing only apps")
    if not isinstance(data["apps"], list) or (not data["apps"] and not allow_empty):
        raise ConfigError("apps must be a non-empty list")
    result = []
    ids = set()
    for index, raw in enumerate(data["apps"], 1):
        if (not isinstance(raw, dict)
                or not {"id", "repository", "asset_pattern", "keep_versions"} <= set(raw)
                or set(raw) - {"id", "repository", "asset_pattern", "keep_versions", "signer_sha256", "gpg_fingerprint", "enabled", "extra_patterns", "removed", "release_channel", "release_tag", "paused_variants", "removed_variants"}):
            raise ConfigError(f"App {index}: unexpected or missing fields")
        app = App(**raw)
        if not isinstance(app.id, str) or not re.fullmatch(
            r"[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+", app.id
        ):
            raise ConfigError(f"App {index}: invalid Android application ID")
        if app.id in ids:
            raise ConfigError(f"App {index}: duplicate application ID")
        if not isinstance(app.repository, str) or not re.fullmatch(
            r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9][A-Za-z0-9_.-]*", app.repository
        ):
            raise ConfigError(f"App {index}: repository must be owner/name")
        if not isinstance(app.asset_pattern, str) or not 1 <= len(app.asset_pattern) <= 256:
            raise ConfigError(f"App {index}: invalid asset pattern")
        try:
            re.compile(app.asset_pattern)
        except (re.error, OverflowError, RecursionError) as exc:
            raise ConfigError(f"App {index}: invalid regular expression") from exc
        if type(app.keep_versions) is not int or not 1 <= app.keep_versions <= 100:
            raise ConfigError(f"App {index}: keep_versions must be an integer from 1 to 100")
        if app.signer_sha256 is not None and (not isinstance(app.signer_sha256, str)
                or not re.fullmatch(r"[0-9a-f]{64}", app.signer_sha256)):
            raise ConfigError(f"App {index}: signer_sha256 must be 64 lowercase hex characters")
        if app.gpg_fingerprint is not None and (not isinstance(app.gpg_fingerprint, str)
                or not re.fullmatch(r"[0-9A-F]{40}|[0-9A-F]{64}", app.gpg_fingerprint)):
            raise ConfigError(f"App {index}: GPG fingerprint must be uppercase hexadecimal")
        if (not isinstance(app.extra_patterns, (list, tuple)) or len(app.extra_patterns) > 7
                or any(not isinstance(p, str) or not 1 <= len(p) <= 256 for p in app.extra_patterns)):
            raise ConfigError(f"App {index}: invalid additional APK filters")
        for pattern in app.extra_patterns:
            try:
                re.compile(pattern)
            except (re.error, OverflowError, RecursionError) as exc:
                raise ConfigError(f"App {index}: invalid additional APK filter") from exc
        if len(set(app.patterns)) != len(app.patterns):
            raise ConfigError(f"App {index}: duplicate APK filters")
        for field in ("paused_variants", "removed_variants"):
            slots = getattr(app, field)
            if (not isinstance(slots, (list, tuple))
                    or any(type(slot) is not int or not 1 <= slot <= len(app.patterns) for slot in slots)
                    or len(set(slots)) != len(slots)):
                raise ConfigError(f"App {index}: invalid {field}")
        if set(app.paused_variants) & set(app.removed_variants):
            raise ConfigError(f"App {index}: conflicting variant states")
        app = replace(app, extra_patterns=tuple(app.extra_patterns),
                      paused_variants=tuple(sorted(app.paused_variants)),
                      removed_variants=tuple(sorted(app.removed_variants)))
        if type(app.removed) is not bool:
            raise ConfigError(f"App {index}: removed must be boolean")
        if type(app.enabled) is not bool:
            raise ConfigError(f"App {index}: enabled must be boolean")
        validate_release_policy(app.release_channel, app.release_tag)
        ids.add(app.id)
        result.append(app)
    return tuple(result)


def validate_release_policy(channel, tag):
    if channel not in RELEASE_CHANNELS or not isinstance(tag, str):
        raise ConfigError("Invalid release channel")
    if channel == "fixed":
        if not valid_release_tag(tag):
            raise ConfigError("A valid release tag is required for a fixed version")
    elif tag:
        raise ConfigError("Release tag is only allowed for a fixed version")
