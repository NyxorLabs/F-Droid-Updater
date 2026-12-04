"""Preview-only scheduled updates of a signed, migrated repository."""
import os
from pathlib import Path
import re
import shutil
import tempfile
import threading
import time
import uuid

from .apk import atomic_json, inspect_apk, validate_policy, VerificationError
from .config import ConfigError, load_config
from .branding import load_branding, prepare_branding, branding_matches
from .github import GitHub, TransferError
from .upstream import verify_release
from .onboarding import connection_files, connection_state, write_connection
from .migration import (audit, credentials, disjoint, export_public, generate,
                        inventory, public_asset, safe_copy_tree, signed_json, verify_repo_icon)
from .repository import RepositoryError, locked, read_object, verify_index
from .scheduler import cycle_lock, emit, read_status, SchedulerError
from .selection import SelectionError
from .staging import sha256_file, stage

FLOOR = "published-floor.json"


def latest_records(packages):
    return {package: max(versions.values(), key=lambda v: v[3])
            for package, versions in packages.items()}


def assert_floor(current, floor):
    for package, record in floor.items():
        now = current.get(package)
        if (now is None or now[3] < record[3]
                or (now[3] == record[3] and now[1] != record[1])):
            raise RepositoryError(f"{package}: published version floor violated")


def current_path(private, public):
    for root, marker in ((private, ".migration-private"), (public, ".migration-public")):
        path = root / marker
        if path.is_symlink() or not path.is_file() or path.read_text() != "migration-rehearsal\n":
            raise RepositoryError("Run migration-prepare before enabling preview updates")
    link = public / "current"
    if not link.is_symlink():
        raise RepositoryError("Missing managed public snapshot")
    relative = link.readlink()
    if (relative.is_absolute() or len(relative.parts) != 2 or relative.parts[0] != "snapshots"
            or not re.fullmatch(r"candidate-[0-9a-f]{32}", relative.parts[1])):
        raise RepositoryError("Invalid public snapshot pointer")
    if (public / "snapshots").is_symlink():
        raise RepositoryError("Unsafe public snapshots directory")
    path = public / relative
    if path.is_symlink() or not path.is_dir():
        raise RepositoryError("Public snapshot missing")
    return path


def verify_current(repo, data, apps, *, allow_empty=False):
    signed = signed_json(repo / "index-v1.jar", data["fingerprint"], deprecated=True)
    expected = inventory(signed, data["repo_url"], allow_empty=allow_empty)
    verify_index(repo, data, expected)
    v2 = read_object(repo / "index-v2.json")
    if v2.get("repo", {}).get("address") != data["repo_url"]:
        raise RepositoryError("Signed v2 URL mismatch")
    verify_repo_icon(repo, v2)
    configured = {app.id: app for app in apps}
    if set(expected) - set(configured):
        raise RepositoryError("Published app missing from configuration")
    if {p.name for p in repo.glob("*.apk")} != {v[0] for vv in expected.values() for v in vv.values()}:
        raise RepositoryError("Published APK inventory mismatch")
    for package, versions in expected.items():
        for name, digest, size, code in versions.values():
            path = repo / name
            if (path.is_symlink() or not path.is_file() or path.stat().st_size != size
                    or sha256_file(path) != digest):
                raise RepositoryError("Published APK bytes differ")
            info = inspect_apk(path)
            validate_policy(configured[package], info, digest)
            if info.version_code != code or sha256_file(path) != digest:
                raise RepositoryError("Published APK metadata mismatch")
    return expected


def check_migrated(source, secrets, private, public, apps):
    """Offline integrity check of an initialized repository or restored copy.

    Never initialize, publish, prune or advance the publication floor.
    The existing private lock serializes this check with repository writers.
    """
    source, secrets, private, public = disjoint(source, secrets, private, public)
    if not private.is_dir() or not public.is_dir():
        raise RepositoryError("Missing managed repository roots")
    with locked(private):
        current = current_path(private, public)
        data, _ = credentials(secrets)
        with tempfile.TemporaryDirectory(prefix="recovery-check-") as tmp:
            report, baseline, _ = audit(source, secrets, apps, Path(tmp), require_pins=True)
        existing = verify_current(current, data, apps)
        high = latest_records(existing)
        assert_floor(high, latest_records(baseline))
        if (private / FLOOR).is_symlink():
            raise RepositoryError("Unsafe publication floor")
        floor = read_object(private / FLOOR)
        if floor.get("fingerprint") != data["fingerprint"] or not isinstance(floor.get("packages"), dict):
            raise RepositoryError("Missing or incompatible publication floor")
        # A truncated floor must not silently permit a rollback of baseline apps.
        assert_floor(floor["packages"], latest_records(baseline))
        assert_floor(high, floor["packages"])
        for name, item in report["public_helpers"].items():
            path = current / name
            if (path.is_symlink() or not path.is_file() or path.stat().st_size != item["size"]
                    or sha256_file(path) != item["sha256"]):
                raise RepositoryError("Published onboarding file mismatch")
        onboarding = "legacy"
        if not report["public_helpers"]:
            onboarding = "generated" if connection_state(current, connection_files(data)) else "missing"
        return {"status": "verified", "onboarding": onboarding, "repo_url": data["repo_url"],
                "fingerprint": data["fingerprint"], "snapshot": current.name,
                "applications": {p: {"versions": len(v), "max_version_code": high[p][3]}
                                 for p, v in existing.items()}}


def select_update(app, versions, asset, path, digest):
    """Only a genuinely newer version can add bytes; known older releases are no-ops."""
    info = inspect_apk(path)
    validate_policy(app, info, digest)
    if sha256_file(path) != digest or path.stat().st_size != asset.size:
        raise VerificationError("Staged APK changed during inspection")
    code = info.version_code
    if versions:
        highest = max(v[3] for v in versions.values())
        if code <= highest:
            if digest in versions and versions[digest][3] == code:
                return None, "unchanged" if code == highest else "known_older"
            raise VerificationError("Unknown downgrade or same-version replacement")
    return (asset.name, digest, asset.size, code), "new"


def retained(versions, count):
    selected = sorted(versions.values(), key=lambda v: v[3], reverse=True)[:count]
    return {v[1]: v for v in selected}


def update_preview(source, secrets, private, public, staging, apps, client=None,
                   stop=None, on_app=lambda *args: None):
    source, secrets, private, public, staging = disjoint(source, secrets, private, public, staging)
    stop = stop or threading.Event()
    with locked(private):
        current = current_path(private, public)
        data, _ = credentials(secrets)
        with tempfile.TemporaryDirectory(prefix="update-", dir=private) as tmp:
            work = Path(tmp)
            report, baseline, legacy = audit(source, secrets, apps, work, require_pins=True)
            existing = verify_current(current, data, apps)
            high = latest_records(existing)
            assert_floor(high, latest_records(baseline))
            # Persist the highest signed publication before network access. The
            # current pointer is the authoritative signed transaction result.
            floor_path = private / FLOOR
            if floor_path.is_symlink():
                raise RepositoryError("Unsafe publication floor")
            floor = read_object(floor_path)
            if floor.get("fingerprint") != data["fingerprint"]:
                raise RepositoryError("Publication floor key mismatch")
            floors = floor.get("packages")
            if not isinstance(floors, dict):
                raise RepositoryError("Invalid publication floor")
            assert_floor(floors, latest_records(baseline))
            assert_floor(high, floors)
            atomic_json(floor_path, {"fingerprint": data["fingerprint"], "packages": high})
            # Helpers are authenticated against the original signed legacy index.
            for name, item in report["public_helpers"].items():
                path = current / name
                if (path.is_symlink() or not path.is_file() or path.stat().st_size != item["size"]
                        or sha256_file(path) != item["sha256"]):
                    raise RepositoryError("Published onboarding file mismatch")
            generated = connection_files(data) if not report["public_helpers"] else {}
            has_connection = connection_state(current, generated) if generated else True
            github = client or GitHub(token=os.environ.get("GITHUB_TOKEN") or None)
            expected = {p: dict(v) for p, v in existing.items()}
            paths = {v[1]: current / v[0] for vv in existing.values() for v in vv.values()}
            failures = False
            for app in apps:
                if stop.is_set():
                    raise SchedulerError("Shutdown requested")
                if not app.signer_sha256:
                    if app.id in existing:
                        raise VerificationError("Published app requires trusted signer")
                    on_app(app.id, {"status": "disabled_unpinned"})
                    continue
                try:
                    asset = github.latest(app)
                    path, digest, _ = stage(staging, app, asset, github)
                    gpg_status = verify_release(app, asset, path, digest, github, secrets / "upstream")
                    versions = expected.setdefault(app.id, {})
                    record, status = select_update(app, versions, asset, path, digest)
                    if record is not None:
                        versions[digest] = record
                        paths[digest] = path
                        expected[app.id] = retained(versions, app.keep_versions)
                    # Preserve all legacy history until a genuine newer release.
                    on_app(app.id, {"status": status, "tag": asset.tag, "upstream_gpg": gpg_status,
                                   "version_code": max(v[3] for v in expected[app.id].values())})
                except (SelectionError, TransferError, VerificationError, OSError) as exc:
                    failures = True
                    on_app(app.id, {"status": "failed",
                                   "error": "I/O error" if isinstance(exc, OSError) else str(exc)})
            if failures:
                raise RepositoryError("At least one application failed; public snapshot preserved")
            if stop.is_set():
                raise SchedulerError("Shutdown requested")
            # Apply branding only inside the same verified publication transaction.
            branding = load_branding(secrets)
            if report["public_helpers"] and set(expected) - set(baseline):
                legacy = dict(legacy, description="Official developer-signed Android APKs mirrored from GitHub. Detached upstream signatures verified where required.")
            legacy = prepare_branding(source, secrets, legacy, work, branding)
            current_meta = signed_json(current / "index-v1.jar", data["fingerprint"],
                                       deprecated=True)["repo"]
            branding_changed = bool(branding and not branding_matches(
                current, current_meta, legacy, work / "icon.png"))
            if (not branding_changed and has_connection and expected == existing
                    and time.time() - (current / "entry.jar").stat().st_mtime < 86400):
                return "unchanged"
            # Names remain stable for legacy APKs; new APKs retain upstream names.
            records = [v for vv in expected.values() for v in vv.values()]
            if len({v[0] for v in records}) != len(records):
                raise RepositoryError("APK filename collision")
            repo = work / "repo"
            repo.mkdir()
            safe_copy_tree(source / "metadata", work / "metadata")
            (work / "metadata").mkdir(exist_ok=True)
            for name, digest, size, _ in records:
                target = repo / name
                shutil.copyfile(paths[digest], target)
                if target.stat().st_size != size or sha256_file(target) != digest:
                    raise RepositoryError("APK changed while preparing candidate")
            for path in current.rglob("*"):
                rel = path.relative_to(current)
                if path.is_symlink():
                    raise RepositoryError("Unsafe public snapshot symlink")
                if path.is_file() and len(rel.parts) > 1 and public_asset(rel, expected, set()):
                    if rel.parts[0] == "diff" or (branding and rel.parts == ("icons", current_meta.get("icon"))):
                        continue
                    target = repo / rel
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(path, target)
            generate(work, secrets, legacy, expected)
            if branding:
                candidate_meta = signed_json(repo / "index-v1.jar", data["fingerprint"],
                                             deprecated=True)["repo"]
                if not branding_matches(repo, candidate_meta, legacy, work / "icon.png"):
                    raise RepositoryError("Generated repository branding differs from configuration")
            candidate = public / "snapshots" / ("candidate-" + uuid.uuid4().hex)
            link = public / (".next-" + uuid.uuid4().hex)
            try:
                export_public(repo, candidate, expected)
                for name, item in report["public_helpers"].items():
                    target = candidate / name
                    shutil.copyfile(source / "repo" / name, target)
                    if sha256_file(target) != item["sha256"] or target.stat().st_size != item["size"]:
                        raise RepositoryError("Onboarding file changed")
                    target.chmod(0o644)
                if generated:
                    write_connection(candidate, generated)
                if stop.is_set():
                    raise SchedulerError("Shutdown requested")
                link.symlink_to(candidate.relative_to(public), target_is_directory=True)
                os.replace(link, public / "current")
                atomic_json(floor_path, {"fingerprint": data["fingerprint"],
                                         "packages": latest_records(expected)})
                return "published"
            finally:
                link.unlink(missing_ok=True)
                pointer = public / "current"
                if candidate.exists() and (not pointer.is_symlink()
                        or pointer.readlink() != candidate.relative_to(public)):
                    shutil.rmtree(candidate)


def run_migrated_cycle(config, source, secrets, private, public, staging, state,
                       interval=21600, stop=None, client=None, auto_prune=False):
    if type(interval) is not int or not 300 <= interval <= 604800:
        raise SchedulerError("Interval must be 300 to 604800 seconds")
    source, secrets, private, public, staging, state = disjoint(
        source, secrets, private, public, staging, state)
    with cycle_lock(state):
        old = read_status(state)
        report = {"status": "running", "started_at": int(time.time()),
                  "interval": interval, "last_success_at": old.get("last_success_at"),
                  "applications": {}, "publication": "not_attempted", "cleanup": "disabled"}
        def save():
            atomic_json(state / "status.json", report)

        def on_app(app, result):
            report["applications"][app] = result
            save()
            emit("preview_app", app=app, **result)

        save()
        emit("preview_cycle_started", interval=interval)
        try:
            apps = load_config(Path(config))
            report["publication"] = update_preview(source, secrets, private, public,
                                                    staging, apps, client, stop, on_app)
            if auto_prune and not (stop and stop.is_set()):
                from .cleanup import prune_migrated
                report["cleanup"] = "running"
                save()
                plan = prune_migrated(source, secrets, private, public, staging, apps, apply=True)
                report["cleanup"] = "completed"
                report["removed_directories"] = len(plan)
            report["status"] = "success"
            report["last_success_at"] = int(time.time())
        except (ConfigError, RepositoryError, VerificationError, SchedulerError, OSError) as exc:
            if report["cleanup"] == "running":
                report["cleanup"] = "failed"
            report["status"] = "failed"
            report["error"] = "I/O error" if isinstance(exc, OSError) else str(exc)
        except Exception as exc:
            if report["cleanup"] == "running":
                report["cleanup"] = "failed"
            report["status"] = "failed"
            report["error"] = f"Unexpected {type(exc).__name__}"
        report["finished_at"] = int(time.time())
        save()
        emit("preview_cycle_finished", status=report["status"], publication=report["publication"],
             reason=report.get("error"))
        return report["status"] == "success"
