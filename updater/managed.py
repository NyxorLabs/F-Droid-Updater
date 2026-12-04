"""Fresh managed repository: persistent identity, serial updates, atomic publication."""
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
from .branding import repository_icon
from .config import ConfigError
from .github import TransferError
from .migration import credentials, export_public, generate
from .migrated import assert_floor, latest_records, retained, select_update, verify_current
from .onboarding import connection_files, connection_state, write_connection
from .repository import RepositoryError, create_key, key_fingerprint, read_object
from .scheduler import cycle_lock, emit, read_status, SchedulerError
from .selection import SelectionError
from .staging import sha256_file, stage
from .upstream import verify_release

SNAPSHOT = re.compile(r"candidate-[0-9a-f]{32}")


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
    if data["repo_url"] != config["url"] or key_fingerprint(
            secret_dir, key, data["alias"], data["store_password"]) != data["fingerprint"]:
        raise RepositoryError("Repository URL or signing identity changed")
    floor_path = initialized / "floor.json"
    if floor_path.is_symlink():
        raise RepositoryError("Unsafe publication floor")
    floor = read_object(floor_path)
    if floor.get("fingerprint") != data["fingerprint"] or not isinstance(floor.get("packages"), dict):
        raise RepositoryError("Missing or incompatible publication floor")
    return secret_dir, data, floor_path, floor["packages"]


def publish_cycle(paths, config, apps, client, stop=None, on_app=lambda *args: None):
    stop = stop or threading.Event()
    if not apps or any(not app.signer_sha256 for app in apps):
        raise ConfigError("Configure at least one pinned APK source")
    public = paths["public"]
    secret_dir, data, floor_path, floor = identity(paths, config)
    current = current_snapshot(public)
    if current is None and floor:
        raise RepositoryError("Published repository is missing; restore its storage")
    existing = verify_current(current, data, apps) if current else {}
    assert_floor(latest_records(existing), floor)
    helpers = connection_files(data)
    connected = connection_state(current, helpers) if current else False
    # Refresh the persisted floor from the authenticated current snapshot.
    atomic_json(floor_path, {"fingerprint": data["fingerprint"], "packages": latest_records(existing)})
    expected = {p: dict(v) for p, v in existing.items()}
    files = {v[1]: current / v[0] for vv in existing.values() for v in vv.values()}
    # All temporary APK bytes live on the selected bulk-storage volume.
    with tempfile.TemporaryDirectory(prefix="cycle-", dir=paths["work"]) as tmp:
        work = Path(tmp)
        failures = False
        for app in apps:
            if stop.is_set():
                raise SchedulerError("Shutdown requested")
            if not app.enabled:
                on_app(app.id, {"status": "paused"})
                continue
            try:
                asset = client.latest(app)
                path, digest, _ = stage(work / "downloads", app, asset, client)
                gpg_status = verify_release(app, asset, path, digest, client, paths["bootstrap"] / "upstream")
                versions = expected.setdefault(app.id, {})
                record, status = select_update(app, versions, asset, path, digest)
                if record is not None:
                    # Stable unique publication names, independent of upstream filenames.
                    name = f"{app.id}_{record[3]}.apk"
                    versions[digest] = (name, digest, record[2], record[3])
                    files[digest] = path
                    expected[app.id] = retained(versions, app.keep_versions)
                else:
                    expected[app.id] = retained(versions, app.keep_versions)
                on_app(app.id, {"status": status, "tag": asset.tag, "gpg": gpg_status})
            except (SelectionError, TransferError, VerificationError, OSError) as exc:
                failures = True
                on_app(app.id, {"status": "failed", "error": "I/O error" if isinstance(exc, OSError) else str(exc)})
        if failures:
            raise RepositoryError("One or more sources failed; last published snapshot preserved")
        if stop.is_set():
            raise SchedulerError("Shutdown requested")
        if not expected:
            return "waiting"
        branding = read_object(current / "index-v2.json").get("repo", {}) if current else {}
        def localized(value):
            if isinstance(value, dict):
                return value.get("en-US") or next(iter(value.values()), "")
            return value
        branding_matches = (localized(branding.get("name")) == config["name"]
                            and localized(branding.get("description")) == config["description"])
        if (current and connected and branding_matches and expected == existing
                and 0 <= time.time() - (current / "entry.jar").stat().st_mtime < 86400):
            return "unchanged"
        repo = work / "repo"
        repo.mkdir()
        (work / "metadata").mkdir()
        repository_icon(work / "icon.png")
        for versions in expected.values():
            for name, digest, size, _ in versions.values():
                target = repo / name
                if target.exists():
                    raise RepositoryError("APK filename collision")
                shutil.copyfile(files[digest], target)
                if target.stat().st_size != size or sha256_file(target) != digest:
                    raise RepositoryError("APK changed during publication")
        generate(work, secret_dir, config, expected)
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
            if verify_current(candidate, data, apps) != expected:
                raise RepositoryError("Exported snapshot differs from verified inventory")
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
            atomic_json(floor_path, {"fingerprint": data["fingerprint"], "packages": latest_records(expected)})
            return "published"
        finally:
            link.unlink(missing_ok=True)
            if candidate.exists() and (not pointer.is_symlink() or pointer.readlink() != candidate.relative_to(public)):
                shutil.rmtree(candidate)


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
        save()
        try:
            report["publication"] = publish_cycle(paths, config, apps, client, stop, on_app)
            report["status"] = "success"
            report["last_success_at"] = int(time.time())
        except (ConfigError, RepositoryError, TransferError, VerificationError, SchedulerError, OSError) as exc:
            report["status"] = "failed"
            report["error"] = "I/O error" if isinstance(exc, OSError) else str(exc)
        except Exception as exc:
            report["status"] = "failed"
            report["error"] = "Unexpected " + type(exc).__name__
        report["finished_at"] = int(time.time())
        save()
        emit("managed_cycle_finished", status=report["status"], publication=report["publication"])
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
