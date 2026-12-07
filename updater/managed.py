"""Fresh managed repository: persistent identity, serial updates, atomic publication."""
from dataclasses import replace
import os
from pathlib import Path
import re
import secrets
import shutil
import tempfile
import threading
import time
import uuid

from .apk import atomic_json, VerificationError
from .repo_icon import icon_bytes
import hashlib
from .config import ConfigError
from .github import TransferError
from .migration import credentials, export_public, generate, signed_json
from .migrated import assert_floor, latest_records, retained, select_update, verify_current
from .onboarding import connection_files, connection_state, write_connection
from .repository import RepositoryError, create_key, key_fingerprint, read_object, valid_url
from .scheduler import cycle_lock, emit, read_status, SchedulerError
from .selection import SelectionError
from .staging import sha256_file, stage
from .upstream import verify_release

SNAPSHOT = re.compile(r"candidate-[0-9a-f]{32}")
ICON_SCHEMA = 3
APP_ICON = re.compile(r"/icons(?:-[0-9]+)?/[A-Za-z0-9][A-Za-z0-9_.+-]*\.png")


def icon_snapshot_ready(marker, current):
    if current is None or marker.is_symlink():
        return False
    try:
        return read_object(marker) == {"schema": ICON_SCHEMA, "snapshot": current.name}
    except RepositoryError:
        return False


def verify_app_icons(repo, *, report_missing=False):
    """Validate optional icon files against the authenticated v2 index."""
    for package, entry in read_object(repo / "index-v2.json")["packages"].items():
        icons = entry.get("metadata", {}).get("icon")
        if icons is None:
            if report_missing:
                emit("app_icon_unavailable", package=package)
            continue
        if not isinstance(icons, dict) or not icons:
            raise RepositoryError("Invalid signed application icon")
        for item in icons.values():
            if not isinstance(item, dict):
                raise RepositoryError("Invalid signed application icon")
            name, digest, size = item.get("name"), item.get("sha256"), item.get("size")
            if (not isinstance(name, str) or not APP_ICON.fullmatch(name)
                    or not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest)
                    or type(size) is not int or size <= 0):
                raise RepositoryError("Invalid signed application icon")
            path = repo / name[1:]
            if (path.parent.is_symlink() or path.is_symlink() or not path.is_file()
                    or path.stat().st_size != size or sha256_file(path) != digest):
                raise RepositoryError("Application icon differs from signed index")


def sync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def current_snapshot(public):
    pointer = public / "current"
    if not pointer.is_symlink():
        if pointer.exists():
            raise RepositoryError("Invalid public pointer")
        return None
    target = pointer.readlink()
    if (target.is_absolute() or len(target.parts) != 2 or target.parts[0] != "snapshots"
            or not SNAPSHOT.fullmatch(target.parts[1])):
        raise RepositoryError("Invalid public pointer")
    if (public / "snapshots").is_symlink():
        raise RepositoryError("Unsafe snapshots directory")
    current = public / target
    if current.is_symlink() or not current.is_dir():
        raise RepositoryError("Published snapshot is missing")
    return current


def variant_key(app_id, slot):
    return app_id if slot == 0 else f"{app_id}#{slot + 1}"


def variant_name(app_id, code, slot):
    suffix = "" if slot == 0 else f"_v{slot + 1}"
    return f"{app_id}_{code}{suffix}.apk"


def variant_groups(packages, apps):
    """Recover slot identity from authenticated APK filenames, including alpha.7/8."""
    configured = {app.id: app for app in apps}
    groups = {}
    for package, versions in packages.items():
        app = configured.get(package)
        if app is None:
            raise RepositoryError("Published app missing from configuration")
        for digest, record in versions.items():
            name, _, _, code = record
            slots = [slot for slot in range(len(app.patterns))
                     if name == variant_name(package, code, slot)]
            if len(slots) != 1:
                raise RepositoryError("Published APK variant is missing from configuration")
            groups.setdefault(variant_key(package, slots[0]), {})[digest] = record
    return groups


def variant_floor(packages, apps):
    return latest_records(variant_groups(packages, apps))


def identity(paths, config):
    root, public = paths["bootstrap"], paths["public"]
    initialized = root / "initialized"
    if initialized.is_symlink():
        raise RepositoryError("Unsafe signing identity")
    if not initialized.exists():
        if any(public.iterdir()):
            raise RepositoryError("Repository data exists without its original identity")
        # Key and initial floor are committed together on the application volume.
        with tempfile.TemporaryDirectory(prefix=".identity-", dir=root) as tmp:
            candidate = Path(tmp) / "initialized"
            candidate.mkdir(mode=0o700)
            secret_dir = candidate / "secrets"
            secret_dir.mkdir(mode=0o700)
            alias, password = "fdroid", secrets.token_urlsafe(32)
            key = create_key(secret_dir, alias, password, subject="CN=F-Droid Repository")
            fingerprint = key_fingerprint(secret_dir, key, alias, password)
            key.rename(secret_dir / "repo.keystore")
            atomic_json(secret_dir / "migration.json", {
                "fingerprint": fingerprint, "repo_url": config["url"], "alias": alias,
                "store_password": password, "key_password": password})
            atomic_json(candidate / "floor.json", {"fingerprint": fingerprint, "packages": {}})
            sync_dir(secret_dir)
            sync_dir(candidate)
            candidate.rename(initialized)
            sync_dir(root)
    secret_dir = initialized / "secrets"
    if secret_dir.is_symlink() or not secret_dir.is_dir():
        raise RepositoryError("Missing original signing identity")
    data, key = credentials(secret_dir)
    if key_fingerprint(
            secret_dir, key, data["alias"], data["store_password"]) != data["fingerprint"]:
        raise RepositoryError("Repository URL or signing identity changed")
    floor_path = initialized / "floor.json"
    if floor_path.is_symlink():
        raise RepositoryError("Unsafe publication floor")
    floor = read_object(floor_path)
    if floor.get("fingerprint") != data["fingerprint"] or not isinstance(floor.get("packages"), dict):
        raise RepositoryError("Missing or incompatible publication floor")
    retired = floor.get("retired", [])
    if not isinstance(retired, list) or any(not isinstance(key, str) or key not in floor["packages"] for key in retired):
        raise RepositoryError("Invalid retired publication history")
    return secret_dir, data, floor_path, floor["packages"], set(retired)


def publish_cycle(paths, config, apps, client, stop=None, on_app=lambda *args: None, on_phase=lambda *args: None):
    stop = stop or threading.Event()
    if not apps or any(not app.signer_sha256 for app in apps):
        raise ConfigError("Configure at least one pinned APK source")
    public = paths["public"]
    on_phase("identity")
    secret_dir, data, floor_path, floor, retired = identity(paths, config)
    current = current_snapshot(public)
    if current is None and floor:
        raise RepositoryError("Published repository is missing; restore its storage")
    on_phase("verifying_repository")
    # The bootstrap credentials preserve the original key and URL. The
    # authenticated current snapshot is authoritative for the published URL.
    # This avoids a two-file commit between credentials and the public pointer.
    published_data = data
    if current:
        signed = signed_json(current / "index-v1.jar", data["fingerprint"], deprecated=True)
        address = signed.get("repo", {}).get("address")
        if not isinstance(address, str) or not valid_url(address):
            raise RepositoryError("Invalid signed repository URL")
        published_data = dict(data, repo_url=address)
    existing = verify_current(current, published_data, apps, allow_empty=True) if current else {}
    changing_url = current is not None and published_data["repo_url"] != config["url"]
    desired_icon = icon_bytes(paths["config"])
    desired_icon_digest = hashlib.sha256(desired_icon).hexdigest()
    def has_icon(index):
        return any(item.get("sha256") == desired_icon_digest
                   for item in index.get("repo", {}).get("icon", {}).values())
    changing_icon = current is not None and not has_icon(read_object(current / "index-v2.json"))
    data = dict(data, repo_url=config["url"])
    high = variant_floor(existing, apps)
    removed_keys = {variant_key(app.id, slot) for app in apps
                    for slot in range(len(app.patterns))
                    if app.removed or app.variant_state(slot) == "removed"}
    assert_floor(high, {key: record for key, record in floor.items()
                        if key in high or key not in retired | removed_keys})
    floor.update(high)
    retired = set(floor) - set(high)
    helpers = connection_files(data)
    connected = connection_state(current, connection_files(published_data)) if current else False
    # Refresh the persisted floor from the authenticated current snapshot.
    atomic_json(floor_path, {"fingerprint": data["fingerprint"], "packages": floor, "retired": sorted(retired)})
    expected = {p: dict(v) for p, v in existing.items()}
    groups = variant_groups(existing, apps)
    files = {v[1]: current / v[0] for vv in existing.values() for v in vv.values()}
    # All temporary APK bytes live on the selected bulk-storage volume.
    with tempfile.TemporaryDirectory(prefix="cycle-", dir=paths["work"]) as tmp:
        work = Path(tmp)
        failures = 0
        completed = 0
        # A domain change republishes exactly the verified APK inventory,
        # independently of network availability or pending source changes.
        for app in (() if changing_url or changing_icon else apps):
            if stop.is_set():
                raise SchedulerError("Shutdown requested")
            if app.removed:
                expected.pop(app.id, None)
                on_app(app.id, {"status": "removed"})
                completed += 1
                continue
            # A package is a transaction. A later variant failure must not
            # leak earlier variant changes, retention or removals into the
            # signed candidate, nor advance any publication floor.
            source_groups = {
                variant_key(app.id, slot): dict(groups.get(variant_key(app.id, slot), {}))
                for slot in range(len(app.patterns))
            }
            source_files = {}
            try:
                slots = []
                results = []
                for slot in range(len(app.patterns)):
                    key = variant_key(app.id, slot)
                    state = app.variant_state(slot)
                    if state == "removed":
                        source_groups[key] = {}
                        results.append({"slot": slot + 1, "status": "removed"})
                    elif not app.enabled or state == "paused":
                        results.append({"slot": slot + 1, "status": "paused"})
                    else:
                        slots.append(slot)
                assets = []
                if slots:
                    on_phase("checking_releases")
                    on_app(app.id, {"status": "checking_releases", "variants": list(results)})
                    if len(slots) == len(app.patterns):
                        selection = app
                    else:
                        patterns = tuple(app.patterns[slot] for slot in slots)
                        selection = replace(app, asset_pattern=patterns[0], extra_patterns=patterns[1:],
                                            paused_variants=(), removed_variants=())
                    assets = (client.latest_variants(selection) if len(slots) > 1 else [client.latest(selection)])
                    if len(assets) != len(slots) or len({a.id for a in assets}) != len(assets):
                        raise SelectionError("APK variant selection is incomplete or ambiguous")
                for slot, asset in zip(slots, assets):
                    if stop.is_set():
                        raise SchedulerError("Shutdown requested")
                    key = variant_key(app.id, slot)
                    versions = source_groups[key]
                    def progress(received, total):
                        on_app(app.id, {"status": "downloading", "variants": list(results),
                                        "asset": asset.name, "slot": slot + 1, "slots": len(app.patterns),
                                        "received": received, "total": total})
                    on_phase("downloading")
                    # Reuse only bytes in this slot's already authenticated inventory.
                    # Digest-less releases still require a download; GPG policy remains enforced.
                    known = versions.get(asset.digest) if asset.digest else None
                    if known and known[2] == asset.size:
                        path, digest = source_files.get(asset.digest, files.get(asset.digest)), asset.digest
                        progress(asset.size, asset.size)
                    else:
                        progress(0, asset.size)
                        path, digest, _ = stage(work / "downloads", app, asset, client, progress=progress)
                    on_app(app.id, {"status": "verifying_apk", "asset": asset.name,
                                    "slot": slot + 1, "slots": len(app.patterns), "variants": list(results)})
                    gpg_status = verify_release(app, asset, path, digest, client, paths["bootstrap"] / "upstream")
                    record, status = select_update(app, versions, asset, path, digest)
                    if record is not None:
                        if key in floor and (record[3] < floor[key][3]
                                or (record[3] == floor[key][3] and digest != floor[key][1])):
                            raise VerificationError("APK violates retained publication history")
                        name = variant_name(app.id, record[3], slot)
                        versions[digest] = (name, digest, record[2], record[3])
                        source_files[digest] = path
                    source_groups[key] = retained(versions, app.keep_versions)
                    results.append({"slot": slot + 1, "status": status, "asset": asset.name,
                                    "tag": asset.tag, "gpg": gpg_status})
                combined = [v for slot in range(len(app.patterns))
                            for v in source_groups[variant_key(app.id, slot)].values()]
                if len({v[3] for v in combined}) != len(combined):
                    raise VerificationError("Selected APK variants have conflicting versionCodes; F-Droid requires distinct codes")
                if len({v[1] for v in combined}) != len(combined):
                    raise VerificationError("Selected APK variants have conflicting digests")
                # Only a completely verified package contributes files.
                files.update(source_files)
                if combined:
                    expected[app.id] = {v[1]: v for v in combined}
                else:
                    expected.pop(app.id, None)
                status = ("new" if any(r["status"] == "new" for r in results)
                          else "unchanged" if slots else "paused" if combined or any(
                              r["status"] == "paused" for r in results) else "removed")
                on_app(app.id, {"status": status, "variants": sorted(results, key=lambda r: r["slot"])})
                completed += 1
            except (SelectionError, TransferError, VerificationError) as exc:
                failures += 1
                on_app(app.id, {"status": "failed", "error": str(exc),
                                "retained_versions": len(existing.get(app.id, {}))})
        if stop.is_set():
            raise SchedulerError("Shutdown requested")
        if failures and (not completed or (not expected and not current)):
            raise RepositoryError("All usable sources failed; last published snapshot preserved")
        # If nothing changed in a partial cycle, do not churn signed snapshots.
        if failures and current and expected == existing:
            verify_app_icons(current)
            return "unchanged"
        if not expected and not current and not any(app.removed for app in apps):
            return "waiting"
        branding = read_object(current / "index-v2.json").get("repo", {}) if current else {}
        def localized(value):
            if isinstance(value, dict):
                return value.get("en-US") or next(iter(value.values()), "")
            return value
        branding_matches = (localized(branding.get("name")) == config["name"]
                            and localized(branding.get("description")) == config["description"])
        icon_marker = paths["state"] / "app-icon-schema.json"
        if (current and not changing_url and not changing_icon and connected and branding_matches and expected == existing
                and icon_snapshot_ready(icon_marker, current)
                and 0 <= time.time() - (current / "entry.jar").stat().st_mtime < 86400):
            verify_app_icons(current)
            return "unchanged"
        repo = work / "repo"
        repo.mkdir()
        (work / "metadata").mkdir()
        (work / "icon.png").write_bytes(desired_icon)
        for versions in expected.values():
            for name, digest, size, _ in versions.values():
                target = repo / name
                if target.exists():
                    raise RepositoryError("APK filename collision")
                shutil.copyfile(files[digest], target)
                if target.stat().st_size != size or sha256_file(target) != digest:
                    raise RepositoryError("APK changed during publication")
        on_phase("building_index")
        generate(work, secret_dir, config, expected, allow_empty=True, resolve_app_icons=True,
                 repo_url=data["repo_url"])
        verify_app_icons(repo, report_missing=True)
        on_phase("publishing")
        snapshots = public / "snapshots"
        if snapshots.is_symlink():
            raise RepositoryError("Unsafe snapshots directory")
        snapshots.mkdir(mode=0o700, exist_ok=True)
        candidate = snapshots / ("candidate-" + uuid.uuid4().hex)
        pointer = public / "current"
        link = public / (".next-" + uuid.uuid4().hex)
        try:
            export_public(repo, candidate, expected)
            write_connection(candidate, helpers)
            if verify_current(candidate, data, apps, allow_empty=True) != expected:
                raise RepositoryError("Exported snapshot differs from verified inventory")
            verify_app_icons(candidate)
            if not has_icon(read_object(candidate / "index-v2.json")):
                raise RepositoryError("Published repository icon differs from configured icon")
            if stop.is_set():
                raise SchedulerError("Shutdown requested")
            # Flush the candidate before switching the public pointer.
            for path in candidate.rglob("*"):
                if path.is_file():
                    with path.open("rb") as handle:
                        os.fsync(handle.fileno())
            for directory in sorted((p for p in candidate.rglob("*") if p.is_dir()),
                                    key=lambda p: len(p.parts), reverse=True):
                sync_dir(directory)
            sync_dir(candidate)
            sync_dir(snapshots)
            link.symlink_to(candidate.relative_to(public), target_is_directory=True)
            os.replace(link, pointer)
            sync_dir(public)
            high = variant_floor(expected, apps)
            floor.update(high)
            atomic_json(floor_path, {"fingerprint": data["fingerprint"], "packages": floor,
                                     "retired": sorted(set(floor) - set(high))})
            # Mark only a successfully published snapshot; missing raster icons
            # must not cause another publication on every unchanged cycle.
            atomic_json(icon_marker, {"schema": ICON_SCHEMA, "snapshot": candidate.name})
            return "published"
        finally:
            link.unlink(missing_ok=True)
            if candidate.exists() and (not pointer.is_symlink() or pointer.readlink() != candidate.relative_to(public)):
                shutil.rmtree(candidate)


def prune_snapshots(public, *, now=None, grace=86400):
    """Keep current, newest preceding snapshot, and all recent snapshots."""
    now = time.time() if now is None else now
    current = current_snapshot(public)
    if current is None:
        return 0
    snapshots = public / "snapshots"
    candidates = [p for p in snapshots.iterdir()
                  if SNAPSHOT.fullmatch(p.name) and not p.is_symlink() and p.is_dir()
                  and p != current and (p / "entry.jar").is_file()
                  and not (p / "entry.jar").is_symlink()]
    candidates.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    removed = 0
    for path in candidates[1:]:
        if now - path.stat().st_mtime >= grace:
            shutil.rmtree(path)
            removed += 1
    if removed:
        sync_dir(snapshots)
    return removed


def run_cycle(paths, config, apps, client, stop=None):
    state = paths["state"]
    with cycle_lock(state):
        old = read_status(state)
        report = {"status": "running", "started_at": int(time.time()),
                  "last_success_at": old.get("last_success_at"), "interval": config["interval"],
                  "applications": {}, "publication": "not_attempted"}
        def save():
            atomic_json(state / "status.json", report)
        def on_app(app, details):
            report["applications"][app] = details
            save()
        def on_phase(phase):
            report["phase"] = phase
            save()
            emit("managed_phase", phase=phase)
        save()
        emit("managed_cycle_started", applications=len(apps))
        try:
            report["publication"] = publish_cycle(paths, config, apps, client, stop, on_app, on_phase)
            on_phase("cleaning")
            try:
                report["pruned_snapshots"] = prune_snapshots(paths["public"])
            except (OSError, RepositoryError):
                report["cleanup_warning"] = "Snapshot cleanup failed; retry next cycle"
            failed_sources = sum(item.get("status") == "failed"
                                 for item in report["applications"].values())
            if failed_sources:
                # A valid snapshot may have been published, but do not claim
                # all sources succeeded or reset the retry/health clock.
                report["status"] = "partial"
                report["error"] = "Some sources failed; their previous published APKs were retained"
                report["failed_sources"] = failed_sources
            else:
                report["status"] = "success"
                report["last_success_at"] = int(time.time())
        except (ConfigError, RepositoryError, TransferError, VerificationError, SchedulerError, OSError) as exc:
            report["status"] = "failed"
            report["error"] = "I/O error" if isinstance(exc, OSError) else str(exc)
        except Exception as exc:
            report["status"] = "failed"
            report["error"] = "Unexpected " + type(exc).__name__
        # Report the actual public address even if a requested change failed.
        # This is display metadata only; trust is established in publish_cycle.
        try:
            snapshot = current_snapshot(paths["public"])
            if snapshot:
                branding = read_object(snapshot / "index-v2.json").get("repo", {})
                address = branding.get("address")
                icons = branding.get("icon", {})
                for item in icons.values():
                    if item.get("name") == "/icons/icon.png":
                        report["published_icon_sha256"] = item.get("sha256")
                        break
                if isinstance(address, str) and valid_url(address):
                    report["published_url"] = address
        except (OSError, ValueError, RepositoryError):
            pass
        report["finished_at"] = int(time.time())
        save()
        emit("managed_cycle_finished", status=report["status"], publication=report["publication"],
             reason=report.get("error"), failures={k: v.get("error") for k, v in report["applications"].items()
                                                if v.get("status") == "failed"})
        return report["status"] == "success"


class Worker:
    def __init__(self, admin, paths):
        self.admin, self.paths = admin, paths
        self.marker = paths["bootstrap"] / "automatic.json"
        self.wake, self.stop = threading.Event(), threading.Event()

    def enabled(self):
        if self.marker.is_symlink():
            raise RepositoryError("Invalid scheduler marker")
        if not self.marker.exists():
            return False
        if read_object(self.marker) != {"enabled": True}:
            raise RepositoryError("Invalid scheduler marker")
        return True

    def request(self):
        # Called with the admin settings lock held.
        if not self.admin.read() or not self.admin.sources.read():
            raise ConfigError("Save repository settings and add at least one APK first")
        if not self.enabled():
            atomic_json(self.marker, {"enabled": True})
        self.wake.set()

    def status(self):
        return read_status(self.paths["state"])

    def serve(self):
        while not self.stop.is_set():
            delay = 60
            self.wake.clear()
            try:
                with self.admin.lock:
                    enabled = self.enabled()
                    config = self.admin.read()
                    apps = self.admin.sources.read()
                if enabled and config and apps:
                    success = run_cycle(self.paths, config, apps, self.admin.github, self.stop)
                    delay = config["interval"] if success else min(config["interval"], 300)
            except (OSError, ValueError, RepositoryError, SchedulerError) as exc:
                emit("managed_worker_error", reason="Storage or configuration error")
            self.wake.wait(delay)
