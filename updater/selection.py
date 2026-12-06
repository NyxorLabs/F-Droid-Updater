"""Pure stable-release selection; never downloads or publishes files."""
from collections.abc import Mapping
import re

from .config import App
from .filter_match import FilterError, matching_indices


class SelectionError(ValueError):
    """No unambiguous supported asset."""


def release_matches(channel: str, tag: str, release: Mapping) -> bool:
    if release.get("draft") is not False or type(release.get("prerelease")) is not bool:
        return False
    if channel == "stable":
        return release["prerelease"] is False
    if channel == "prerelease":
        return release["prerelease"] is True
    if channel == "fixed":
        return release.get("tag_name") == tag
    return channel == "all"


def release_allowed(app: App, release: Mapping) -> bool:
    return release_matches(app.release_channel, app.release_tag, release)


def select_asset(app: App, release: Mapping) -> Mapping:
    if not release_allowed(app, release):
        raise SelectionError("Only stable published releases are supported" if app.release_channel == "stable"
                             else "Release does not match the configured channel or tag")
    assets = release.get("assets")
    if not isinstance(assets, list):
        raise SelectionError("Release has no asset list")
    matches = [
        item for item in assets
        if isinstance(item, Mapping)
        and isinstance(item.get("name"), str)
        and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.+-]*\.apk", item["name"])
    ]
    try:
        matches = [matches[i] for i in matching_indices(app.asset_pattern, [item["name"] for item in matches])]
    except FilterError as exc:
        raise SelectionError(str(exc)) from exc
    if len(matches) != 1:
        raise SelectionError(f"{app.id}: expected exactly one matching APK, found {len(matches)}")
    return matches[0]
