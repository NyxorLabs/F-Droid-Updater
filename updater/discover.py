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


class VariantConflict(ConfigError):
    def __init__(self, package, code, first, second):
        self.package, self.code, self.first, self.second = package, code, first, second
        super().__init__("Selected APKs share the same package and versionCode; select only one of those variants")


def filename_rule(asset, info, assets):
    # Replace only a single literal version token, retaining the variant suffix.
    # Unknown naming schemes remain exact until manually edited.
    tokens = sorted({info.version_name, asset.tag, asset.tag.removeprefix("v")},
                    key=len, reverse=True)
    pattern = re.escape(asset.name)
    for token in tokens:
        if not re.fullmatch(r"[0-9]+(?:[._-][0-9]+)+", token):
            continue
        hits = list(re.finditer(r"(?<![0-9])" + re.escape(token) + r"(?![0-9])", asset.name))
        if len(hits) == 1:
            hit = hits[0]
            pattern = (re.escape(asset.name[:hit.start()]) + r"[0-9]+(?:[._-][0-9]+)+"
                       + re.escape(asset.name[hit.end():]))
            break
    if sum(bool(re.fullmatch(pattern, item.name)) for item in assets) != 1:
        pattern = re.escape(asset.name)
    if len(pattern) > 256 or sum(bool(re.fullmatch(pattern, item.name)) for item in assets) != 1:
        raise SelectionError("Cannot derive an unambiguous filename filter")
    return pattern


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
