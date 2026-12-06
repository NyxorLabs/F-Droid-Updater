"""Inspect selected release APKs, deriving pins and conservative filename rules."""
from dataclasses import replace
from pathlib import Path
import re
import tempfile
from types import SimpleNamespace

from .apk import inspect_apk, VerificationError
from .config import App, ConfigError, parse_config
from .staging import stage, sha256_file
from .selection import SelectionError
from .filter_match import FilterError, matching_indices


class VariantConflict(ConfigError):
    def __init__(self, package, code, first, second):
        self.package, self.code, self.first, self.second = package, code, first, second
        super().__init__("Selected APKs share the same package and versionCode; select only one of those variants")


# Generalize only version text actually reported by the inspected APK or
# release tag. Keep the surrounding filename (including ABI) literal.
NUMERIC_VERSION = r"[0-9]+(?:[._-][0-9]+)+"
PRERELEASE = r"[._-](?i:alpha|beta|rc|test|nightly|preview|dev)(?:[._-]?[0-9]+(?:[._-][0-9]+)*)?"
VERSION_RULE = NUMERIC_VERSION + "(?:" + PRERELEASE + ")?"
ISSUE_VERSION = re.compile(
    "(" + NUMERIC_VERSION + r")([._-]issue[._-][0-9]+)(" + PRERELEASE + ")",
    re.IGNORECASE)


def filename_rule(asset, info, assets):
    # Unknown version conventions and ambiguous matches stay literal. Never
    # infer an ABI, branch, issue number, or arbitrary filename wildcard.
    tokens = sorted({info.version_name, asset.tag,
                     asset.tag.removeprefix("v"), info.version_name.removeprefix("v")},
                    key=lambda value: (-len(value), value))
    pattern = re.escape(asset.name)
    for token in tokens:
        if not token:
            continue
        hits = list(re.finditer(r"(?<![0-9])" + re.escape(token) + r"(?![0-9])", asset.name))
        if not hits:
            continue
        if len(hits) != 1:
            break
        # The longest matching metadata token wins. Do not silently use a
        # shorter numeric prefix of an unknown longer version.
        normalized = token.removeprefix("v")
        lead = "v" if token != normalized else ""
        if re.fullmatch(VERSION_RULE, normalized):
            rule = lead + VERSION_RULE
        elif (issue := ISSUE_VERSION.fullmatch(normalized)):
            # An issue-specific build is not interchangeable with another issue.
            rule = lead + NUMERIC_VERSION + re.escape(issue[2]) + PRERELEASE
        else:
            break
        hit = hits[0]
        pattern = re.escape(asset.name[:hit.start()]) + rule + re.escape(asset.name[hit.end():])
        break
    names = [item.name for item in assets]
    try:
        if len(pattern) > 256 or len(matching_indices(pattern, names)) != 1:
            pattern = re.escape(asset.name)
        if len(pattern) > 256 or len(matching_indices(pattern, names)) != 1:
            raise SelectionError("Cannot derive an unambiguous filename filter")
    except FilterError as exc:
        raise SelectionError(str(exc)) from exc
    return pattern


def review_patterns(candidates, evidence, names, submitted):
    """Bind editable filters to the exact APKs already verified by the wizard."""
    if len(submitted) != len(evidence) or not 1 <= len(submitted) <= 8:
        raise ConfigError("Provide one filename filter for every inspected APK")
    result = []
    offset = 0
    for app in candidates:
        selected = [item[0] for item in evidence if item[2].package == app.id]
        if len(selected) != len(app.patterns):
            raise ConfigError("Incomplete certificate inspection")
        patterns = tuple(submitted[offset:offset + len(selected)])
        offset += len(selected)
        for pattern, filename in zip(patterns, selected):
            if not isinstance(pattern, str) or not 1 <= len(pattern) <= 256:
                raise ConfigError("APK filename filter must contain 1 to 256 characters")
            try:
                matches = [names[i] for i in matching_indices(pattern, names)]
            except FilterError as exc:
                raise ConfigError(str(exc)) from exc
            if matches != [filename]:
                raise ConfigError("Each filter must match only its inspected APK in this release")
        result.append(replace(app, asset_pattern=patterns[0], extra_patterns=patterns[1:]))
    if offset != len(submitted):
        raise ConfigError("Incomplete certificate inspection")
    return parse_config({"apps": [vars(app) for app in result]})


def check_existing_filters(existing, incoming, names):
    """Do not append a second slot that matches an existing slot's APK."""
    by_id = {app.id: app for app in existing}
    for app in incoming:
        previous = by_id.get(app.id)
        if previous is None:
            continue
        for pattern in app.patterns:
            if pattern in previous.patterns:
                continue
            try:
                matched = [names[i] for i in matching_indices(pattern, names)]
                overlap = any(matching_indices(old, matched) for old in previous.patterns)
            except FilterError as exc:
                raise ConfigError(str(exc)) from exc
            if overlap:
                raise ConfigError("New filter overlaps an existing variant; edit the existing source instead")


def inspect_selected(client, assets, ids, work, keep, inspector=inspect_apk, *, evidence=None):
    chosen = [asset for asset in assets if asset.id in ids]
    if len(chosen) != len(ids) or not chosen or len(chosen) > 8:
        raise ConfigError("Select up to 8 APKs from the displayed release")
    if sum(a.size for a in chosen) > 2 * 1024**3:
        raise ConfigError("Selected APKs exceed the 2 GiB inspection limit")
    apps = {}
    codes = {}
    with tempfile.TemporaryDirectory(prefix="inspect-", dir=work) as directory:
        for asset in chosen:
            path, digest, _ = stage(Path(directory), SimpleNamespace(id="inspect"), asset, client)
            info = inspector(path)
            if sha256_file(path) != digest:
                raise VerificationError("APK changed during inspection")
            pattern = filename_rule(asset, info, assets)
            if evidence is not None:
                # The review uses metadata from these exact verified bytes,
                # never a browser-supplied digest or certificate.
                evidence.append((asset.name, asset.tag, info, digest))
            previous = apps.get(info.package)
            seen = codes.setdefault(info.package, {})
            if info.version_code in seen:
                raise VariantConflict(info.package, info.version_code, seen[info.version_code], asset.name)
            seen[info.version_code] = asset.name
            if previous:
                if previous.signer_sha256 != info.signer_sha256 or previous.repository != asset.repository:
                    raise ConfigError("Selected APK variants have different certificates or repositories")
                apps[info.package] = replace(previous, extra_patterns=(*previous.extra_patterns, pattern))
            else:
                apps[info.package] = App(info.package, asset.repository, pattern, keep, info.signer_sha256)
    return parse_config({"apps": [vars(app) for app in apps.values()]})
