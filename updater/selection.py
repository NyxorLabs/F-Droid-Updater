"""Pure stable-release selection; never downloads or publishes files."""
from collections.abc import Mapping
import re

from .config import App


class SelectionError(ValueError):
    """No unambiguous supported asset."""


def select_asset(app: App, release: Mapping) -> Mapping:
    if release.get("draft") is not False or release.get("prerelease") is not False:
        raise SelectionError("Only stable published releases are supported")
    assets = release.get("assets")
    if not isinstance(assets, list):
        raise SelectionError("Release has no asset list")
    matches = [
        item for item in assets
        if isinstance(item, Mapping)
        and isinstance(item.get("name"), str)
        and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.+-]*\.apk", item["name"])
        and re.fullmatch(app.asset_pattern, item["name"])
    ]
    if len(matches) != 1:
        raise SelectionError(f"{app.id}: expected exactly one matching APK, found {len(matches)}")
    return matches[0]
