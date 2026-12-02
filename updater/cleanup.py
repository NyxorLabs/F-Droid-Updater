"""Conservative cleanup of managed published snapshots and proven old downloads."""
import re
import shutil
import stat
import time

from .migration import credentials, disjoint, public_asset, LEGACY_HELPERS
from .migrated import current_path, verify_current, latest_records, assert_floor, FLOOR
from .repository import RepositoryError, locked, read_object
from .staging import sha256_file

MIN_AGE = 48 * 3600
KEEP_BACKUPS = 2


def regular_tree(root, expected):
    approved = {v[0] for vv in expected.values() for v in vv.values()}
    for path in root.rglob("*"):
        mode = path.lstat().st_mode
        if stat.S_ISDIR(mode):
            continue
        if not stat.S_ISREG(mode):
            return False
        rel = path.relative_to(root)
        if not public_asset(rel, expected, approved) and not (
                len(rel.parts) == 1 and path.name in LEGACY_HELPERS):
            return False
    return True


def signed_timestamp(path, now):
    # verify_current authenticates index-v2.json before this function is called.
    repo = read_object(path / "index-v2.json").get("repo")
    timestamp = repo.get("timestamp") if isinstance(repo, dict) else None
    if type(timestamp) is not int or timestamp <= 0 or timestamp > (now + 300) * 1000:
        raise RepositoryError("Invalid signed repository timestamp; cleanup blocked")
    return timestamp


def prune_migrated(source, secrets, private, public, staging, apps, apply=False, now=None):
    """Dry run by default; never remove backup source, signing material or unknown files."""
    source, secrets, private, public, staging = disjoint(source, secrets, private, public, staging)
    now = time.time() if now is None else now
    with locked(private), locked(staging):
        current = current_path(private, public)
        data, _ = credentials(secrets)
        expected = verify_current(current, data, apps)
        signed_timestamp(current, now)
        if not regular_tree(current, expected):
            raise RepositoryError("Unrecognized file in current snapshot; cleanup blocked")
        floor = read_object(private / FLOOR)
        if floor.get("fingerprint") != data["fingerprint"] or not isinstance(floor.get("packages"), dict):
            raise RepositoryError("Missing or incompatible publication floor")
        assert_floor(latest_records(expected), floor["packages"])
        # Preserve the newest two other managed snapshots, irrespective of age.
        snapshots = public / "snapshots"
        others = [p for p in snapshots.iterdir() if p != current and
                  re.fullmatch(r"candidate-[0-9a-f]{32}", p.name) and
                  not p.is_symlink() and p.is_dir()]
        protected = {v[1] for vv in expected.values() for v in vv.values()}
        expired = {}
        plan = []
        # Authenticate all candidates before planning any deletion. Rank by
        # signed publication time, not directory mtime (which changes on edits).
        verified = []
        for path in others:
            inventory = verify_current(path, data, apps)
            if not regular_tree(path, inventory):
                raise RepositoryError("Unrecognized file in managed snapshot; cleanup blocked")
            verified.append((signed_timestamp(path, now), path, inventory))
        verified.sort(key=lambda entry: (entry[0], entry[1].name), reverse=True)
        cutoff = verified[min(KEEP_BACKUPS, len(verified))-1][0] if verified else 0
        for timestamp, path, inventory in verified:
            digests = {v[1]: v for vv in inventory.values() for v in vv.values()}
            # Keep all snapshots tied at the backup boundary.
            if timestamp >= cutoff or now - timestamp / 1000 < MIN_AGE:
                protected.update(digests)
            else:
                expired.update(digests)
                plan.append(("snapshot", path))
        # Only clean complete, exact receipt/APK pairs previously published in
        # an authenticated expired snapshot. Unknown/quarantined data remains.
        for app in apps:
            parent = staging / app.id
            if parent.is_symlink() or not parent.is_dir():
                continue
            for path in parent.iterdir():
                if (path.is_symlink() or not path.is_dir() or not path.name.isdecimal()
                        or now - path.stat().st_mtime < MIN_AGE):
                    continue
                try:
                    receipt = path / "receipt.json"
                    if receipt.is_symlink() or not receipt.is_file():
                        continue
                    item = read_object(receipt)
                    name, digest = item.get("name"), item.get("sha256")
                    if (not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.+-]*\.apk", name)
                            or not isinstance(digest, str) or digest not in expired or digest in protected
                            or item.get("repository") != app.repository
                            or type(item.get("asset_id")) is not int or str(item["asset_id"]) != path.name):
                        continue
                    apk = path / name
                    if {p.name for p in path.iterdir()} != {name, "receipt.json"}:
                        continue
                    if (apk.is_symlink() or not apk.is_file() or apk.stat().st_size != item.get("size")
                            or sha256_file(apk) != digest
                            or item.get("upstream_sha256") not in (None, digest)):
                        continue
                    plan.append(("staging", path))
                except (RepositoryError, OSError):
                    continue
        if apply:
            # Remove staging first so a crash cannot lose the signed evidence
            # needed for a later cleanup. Protected snapshots are never removed.
            for kind, path in sorted(plan, key=lambda x: x[0] != "staging"):
                shutil.rmtree(path)
        return [{"kind": kind, "path": str(path)} for kind, path in plan]
