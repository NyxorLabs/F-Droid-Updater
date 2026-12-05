"""Build signed, isolated test repository snapshots from accepted APKs."""
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import tempfile
import time
from urllib.parse import urlsplit
import uuid

import yaml

from .apk import atomic_json, inspect_apk, validate_policy, VerificationError
from .staging import sha256_file
from .runtime import tool_identity_environment

MARKER = "test-only.json"
ALIAS = "fdroid-test"
DEFAULT_URL = "https://example.invalid/fdroid/repo"


class RepositoryError(RuntimeError):
    """Test repository operation failed safely."""


def command(args, cwd, password=None, binary=False):
    # Do not expose GitHub credentials or private keys in process arguments/logs.
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"),
           "HOME": str(cwd), "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8",
           **tool_identity_environment()}
    if password is not None:
        env["FDROID_TEST_PASSWORD"] = password
    try:
        result = subprocess.run(args, cwd=cwd, env=env, capture_output=True,
                                timeout=600, check=False)
    except (OSError, subprocess.TimeoutExpired):
        raise RepositoryError(f"{args[0]} unavailable or timed out") from None
    if result.returncode:
        # fdroid and Java may print configuration values; do not dump raw logs.
        raise RepositoryError(f"{args[0]} failed (exit {result.returncode})")
    return result.stdout if binary else result.stdout.decode("utf-8", "replace")


@contextmanager
def locked(root):
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (root / ".lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def valid_url(url):
    try:
        p = urlsplit(url)
        return (p.scheme == "https" and bool(p.hostname) and p.path.endswith("/repo")
                and not (p.username or p.password or p.query or p.fragment)
                and p.port in (None, 443))
    except ValueError:
        return False


def read_object(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise RepositoryError(f"Missing or invalid {path.name}") from None
    if not isinstance(data, dict):
        raise RepositoryError(f"Invalid {path.name}")
    return data


def create_key(directory, alias, password, subject="CN=F-Droid test only"):
    key = directory / "keystore.p12"
    command(["keytool", "-genkeypair", "-keystore", str(key),
             "-storetype", "PKCS12", "-alias", alias, "-keyalg", "RSA",
             "-keysize", "3072", "-validity", "10000", "-dname", subject,
             "-storepass:env", "FDROID_TEST_PASSWORD", "-noprompt"],
            directory, password)
    key.chmod(0o600)
    return key


def key_fingerprint(directory, key, alias, password):
    cert = command(["keytool", "-exportcert", "-keystore", str(key), "-alias", alias,
                    "-storepass:env", "FDROID_TEST_PASSWORD"], directory, password, binary=True)
    return hashlib.sha256(cert).hexdigest()


def init_test(root, url=DEFAULT_URL):
    root = Path(root).resolve()
    if not valid_url(url):
        raise RepositoryError("Test URL must be HTTPS and end with /repo")
    with locked(root):
        if (root / MARKER).exists():
            state = load_test(root)
            if state["url"] != url:
                raise RepositoryError("Test repository URL differs; use a new empty volume")
            return state["fingerprint"]
        if any(p.name != ".lock" for p in root.iterdir()):
            raise RepositoryError("Refusing to initialize a nonempty directory")
        keydir = root / "signing"
        keydir.mkdir(mode=0o700)
        password = secrets.token_urlsafe(32)
        key = create_key(keydir, ALIAS, password)
        atomic_json(keydir / "credentials.json", {"password": password})
        fingerprint = key_fingerprint(keydir, key, ALIAS, password)
        atomic_json(root / MARKER, {"purpose": "development-test-only",
                                    "url": url, "fingerprint": fingerprint})
        return fingerprint


def load_test(root):
    state = read_object(root / MARKER)
    if (state.get("purpose") != "development-test-only"
            or not isinstance(state.get("url"), str) or not valid_url(state["url"])
            or not isinstance(state.get("fingerprint"), str)
            or not re.fullmatch(r"[0-9a-f]{64}", state["fingerprint"])):
        raise RepositoryError("Not an initialized test-only repository")
    return state


def accepted_versions(staging, app):
    """Read trusted decisions under the staging lock; highest ledger is mandatory."""
    appdir = staging / app.id
    ledger = read_object(appdir / "accepted.json")
    latest = ledger.get("asset_id")
    highest = ledger.get("version_code")
    if (type(latest) is not int or latest <= 0 or type(highest) is not int
            or not 1 <= highest <= 2100000000 or ledger.get("repository") != app.repository):
        raise RepositoryError(f"{app.id}: invalid acceptance ledger")
    records = {}
    for directory in appdir.iterdir():
        if not re.fullmatch(r"[1-9][0-9]*", directory.name):
            continue
        if directory.is_symlink() or not directory.is_dir():
            raise RepositoryError(f"{app.id}: unsafe staging directory")
        decision_path = directory / "verification.json"
        if not decision_path.is_file():
            continue
        decision = read_object(decision_path)
        if decision.get("status") != "accepted":
            continue
        asset_id = int(directory.name)
        code = decision.get("version_code")
        digest = decision.get("sha256")
        if (decision.get("asset_id") != asset_id or decision.get("package") != app.id
                or decision.get("repository") != app.repository or not app.signer_sha256
                or decision.get("signer_sha256") != app.signer_sha256
                or type(code) is not int or not 1 <= code <= highest
                or not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest)):
            raise RepositoryError(f"{app.id}: incompatible historical acceptance")
        if asset_id == latest and any(decision.get(k) != v for k, v in ledger.items()):
            raise RepositoryError(f"{app.id}: latest acceptance differs from ledger")
        receipt = read_object(directory / "receipt.json")
        name = receipt.get("name")
        if (not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.+-]*\.apk", name)
                or not re.fullmatch(app.asset_pattern, name)
                or receipt.get("sha256") != digest or receipt.get("asset_id") != asset_id
                or receipt.get("repository") != app.repository
                or receipt.get("tag") != decision.get("tag")
                or receipt.get("upstream_sha256") not in (None, digest)
                or type(receipt.get("size")) is not int or receipt["size"] <= 0):
            raise RepositoryError(f"{app.id}: acceptance/receipt mismatch")
        source = directory / name
        if source.is_symlink() or not source.is_file() or source.stat().st_size != receipt["size"]:
            raise RepositoryError(f"{app.id}: staged APK missing or changed")
        record = (code, digest, source, decision, receipt)
        if code in records:
            if records[code][1] != digest:
                raise RepositoryError(f"{app.id}: conflicting accepted APKs for versionCode")
            # A repeated release may reuse the same version and identical bytes.
            # Prefer the highest ledger's asset; otherwise deterministic asset ID.
            old_id = records[code][3]["asset_id"]
            if asset_id == latest or (old_id != latest and asset_id > old_id):
                records[code] = record
        else:
            records[code] = record
    if highest not in records or records[highest][3]["asset_id"] != latest:
        raise RepositoryError(f"{app.id}: latest accepted APK unavailable or quarantined")
    return [records[code] for code in sorted(records, reverse=True)]


def collect(staging, apps, destination, inspector=inspect_apk):
    """Revalidate selected historical versions while holding the staging writer lock."""
    expected = {}
    if not staging.is_dir():
        raise RepositoryError("Staging directory is missing")
    with locked(staging):
        for app in apps:
            versions = {}
            for code, digest, source, decision, receipt in accepted_versions(staging, app)[:app.keep_versions]:
                target = destination / f"{app.id}_{code}.apk"
                with source.open("rb") as reader, target.open("xb") as writer:
                    shutil.copyfileobj(reader, writer, 1024 * 1024)
                if sha256_file(target) != digest:
                    raise RepositoryError(f"{app.id}: APK bytes changed")
                info = inspector(target)
                # The highest-version ledger blocks new downgrades; already accepted
                # history is intentionally eligible for publication.
                validate_policy(app, info, digest)
                if (info.version_code != code or info.version_name != decision.get("version_name")
                        or sha256_file(target) != digest):
                    raise RepositoryError(f"{app.id}: APK no longer matches acceptance")
                versions[digest] = (target.name, digest, target.stat().st_size, code)
            expected[app.id] = versions
    return expected


def check_index(index, expected):
    packages = index.get("packages")
    if not isinstance(packages, dict) or set(packages) != set(expected):
        raise RepositoryError("Index package IDs do not match approved APKs")
    for package, approved in expected.items():
        try:
            versions = packages[package]["versions"]
            if set(versions) != set(approved):
                raise RepositoryError("Index contains unexpected versions")
            for digest, (name, _, size, code) in approved.items():
                item = versions[digest]
                entry = item["file"]
                if (entry["name"] != "/" + name or entry["sha256"] != digest
                        or entry["size"] != size or item["manifest"]["versionCode"] != code):
                    raise RepositoryError("Index APK metadata differs from approved bytes")
        except (KeyError, TypeError):
            raise RepositoryError("Malformed F-Droid index") from None


def current_snapshot(root):
    current = root / "current"
    if not current.is_symlink():
        if current.exists():
            raise RepositoryError("Current snapshot is not a managed symlink")
        return None
    target = current.readlink()
    if (target.is_absolute() or len(target.parts) != 3 or target.parts[0] != "snapshots"
            or not re.fullmatch(r"snapshot-[A-Za-z0-9_-]+", target.parts[1])
            or target.parts[2] != "repo"):
        raise RepositoryError("Unsafe current snapshot pointer")
    directory = root / target.parent
    if directory.is_symlink() or not directory.is_dir() or not (directory / "repo").is_dir():
        raise RepositoryError("Current snapshot is missing")
    return directory.name


def prune_test(root, staging, apps, apply=False):
    """Explicit, conservative cleanup of test-only snapshots and expired accepted APKs."""
    root, staging = Path(root).resolve(), Path(staging).resolve()
    if root == staging or root.is_relative_to(staging) or staging.is_relative_to(root):
        raise RepositoryError("Staging and test repository must be separate")
    state = load_test(root)
    with locked(root), locked(staging):
        current = current_snapshot(root)
        if current is None:
            raise RepositoryError("Publish a complete test snapshot before cleanup")
        snapshots = root / "snapshots"
        if snapshots.is_symlink():
            raise RepositoryError("Unsafe snapshots directory")
        active = snapshots / current
        manifest = read_object(active / "snapshot.json")
        if manifest.get("fingerprint") != state["fingerprint"]:
            raise RepositoryError("Current snapshot key differs")
        previous = manifest.get("previous")
        protected = {current}
        if previous is not None:
            if not isinstance(previous, str) or not re.fullmatch(r"snapshot-[A-Za-z0-9_-]+", previous):
                raise RepositoryError("Invalid previous snapshot pointer")
            protected.add(previous)

        # Cleanup is blocked if config or newly accepted versions differ from the
        # current snapshot. Never remove the latest accepted or an unpublished update.
        expected = {}
        expired = []
        for app in apps:
            records = accepted_versions(staging, app)
            keep = records[:app.keep_versions]
            expected[app.id] = {}
            for code, digest, source, decision, receipt in keep:
                name = f"{app.id}_{code}.apk"
                target = active / "repo" / name
                if (target.is_symlink() or not target.is_file()
                        or target.stat().st_size != receipt["size"]
                        or sha256_file(target) != digest or sha256_file(source) != digest):
                    raise RepositoryError("Retained APK bytes differ; publish again before cleanup")
                expected[app.id][digest] = [name, digest, receipt["size"], code]
            for code, digest, source, decision, receipt in records[app.keep_versions:]:
                # Do not touch quarantined, unverified, unknown or duplicate assets.
                directory = source.parent
                if ({p.name for p in directory.iterdir()} ==
                        {source.name, "receipt.json", "verification.json"}
                        and all(p.is_file() and not p.is_symlink() for p in directory.iterdir())
                        and sha256_file(source) == digest):
                    expired.append(directory)
        if manifest.get("packages") != expected:
            raise RepositoryError("Current snapshot does not match retention policy; publish again")
        obsolete = []
        for directory in sorted(snapshots.iterdir()):
            if (directory.name in protected or directory.is_symlink() or not directory.is_dir()
                    or not re.fullmatch(r"snapshot-[A-Za-z0-9_-]+", directory.name)):
                continue
            marker = directory / "snapshot.json"
            if marker.is_symlink() or not marker.is_file():
                continue
            old = read_object(marker)
            if old.get("fingerprint") == state["fingerprint"]:
                obsolete.append(directory)
        # Keep a complete previous snapshot for recovery. No signing material or
        # accepted.json high-water ledger is ever a deletion candidate.
        plan = [("snapshot", str(p)) for p in obsolete] + [("staged", str(p)) for p in expired]
        if apply:
            for directory in obsolete + expired:
                shutil.rmtree(directory)
        return plan


def build_index(work, state, signing, expected):
    from PIL import Image
    password = read_object(signing / "credentials.json").get("password")
    if not isinstance(password, str) or not password:
        raise RepositoryError("Missing test signing credentials")
    key = signing / "keystore.p12"
    if key_fingerprint(signing, key, ALIAS, password) != state["fingerprint"]:
        raise RepositoryError("Test repository signing key changed")
    Image.new("RGB", (96, 96), (40, 100, 160)).save(work / "icon.png")
    config = {
        "repo_url": state["url"], "repo_name": "NyxorLabs F-Droid TEST ONLY",
        "repo_description": "Isolated development repository, not production",
        "repo_icon": "icon.png", "archive_older": 0,
        "keystore": str(key), "repo_keyalias": ALIAS, "keystorepass": password,
        "keypass": password, "keydname": "CN=F-Droid test only",
        "aapt": "/usr/bin/aapt", "apksigner": "/usr/bin/apksigner",
        "jarsigner": "/usr/bin/jarsigner", "keytool": "/usr/bin/keytool",
    }
    config_path = work / "config.yml"
    fd = os.open(config_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        yaml.safe_dump(config, handle)
    try:
        command(["fdroid", "update", "--create-metadata"], work)
    finally:
        config_path.unlink(missing_ok=True)
    verify_index(work / "repo", state, expected)


def read_signed_index(path, fingerprint, *, legacy=False):
    """Read only the authenticated JSON entry, via an independent Java process."""
    path = Path(path)
    if path.is_symlink() or not path.is_file() or not re.fullmatch(r"[0-9a-f]{64}", fingerprint):
        raise RepositoryError("Invalid signed index input")
    java_dir = Path(__file__).resolve().parents[1] / "java"
    try:
        raw = command(["java", "-Xmx512m", "-cp", str(java_dir), "VerifyIndex",
                       str(path.resolve()), fingerprint, "v1" if legacy else "entry"],
                      path.parent, binary=True)
        def unique(pairs):
            obj = {}
            for key, value in pairs:
                if key in obj:
                    raise ValueError("Duplicate JSON key")
                obj[key] = value
            return obj
        def invalid_constant(value):
            raise ValueError("Invalid JSON constant")
        result = json.loads(raw.decode("utf-8"), object_pairs_hook=unique,
                            parse_constant=invalid_constant)
        if not isinstance(result, dict):
            raise ValueError("Expected index object")
        return result
    except (RepositoryError, OSError, ValueError, UnicodeError, RecursionError):
        raise RepositoryError(f"Signature or fingerprint check failed: {path.name}") from None


def verify_index(repo, state, expected):
    signed = read_signed_index(repo / "entry.jar", state["fingerprint"])
    path = repo / "index-v2.json"
    try:
        entry = signed["index"]
        if entry["name"] != "/index-v2.json" or entry["sha256"] != sha256_file(path):
            raise RepositoryError("Signed entry does not authenticate index-v2.json")
    except (KeyError, TypeError, OSError):
        raise RepositoryError("Invalid signed index entry") from None
    check_index(read_object(path), expected)
    if not (repo / "index-v1.jar").is_file():
        raise RepositoryError("Missing compatibility index-v1.jar")


def snapshot_matches(work, state, expected, max_age=86400):
    """Reuse a recent snapshot only after checking signed index and every APK."""
    try:
        manifest = read_object(work / "snapshot.json")
        if (manifest.get("fingerprint") != state["fingerprint"]
                or manifest.get("packages") != json.loads(json.dumps(expected))
                or not 0 <= time.time() - (work / "snapshot.json").stat().st_mtime < max_age):
            return False
        repo = work / "repo"
        approved = [v for versions in expected.values() for v in versions.values()]
        if {p.name for p in repo.glob("*.apk")} != {v[0] for v in approved}:
            return False
        for name, digest, size, _ in approved:
            path = repo / name
            if (path.is_symlink() or not path.is_file() or path.stat().st_size != size
                    or sha256_file(path) != digest):
                return False
        verify_index(repo, state, expected)
        return True
    except (RepositoryError, OSError, ValueError):
        return False


def publish_test(root, staging, apps, inspector=inspect_apk, builder=build_index,
                 skip_unchanged=False):
    root, staging = Path(root).resolve(), Path(staging).resolve()
    if root == staging or root.is_relative_to(staging) or staging.is_relative_to(root):
        raise RepositoryError("Staging and test repository must be separate")
    # Check before creating anything; never initialize or alter a production directory.
    state = load_test(root)
    with locked(root):
        snapshots = root / "snapshots"
        if snapshots.is_symlink():
            raise RepositoryError("Unsafe snapshots directory")
        snapshots.mkdir(mode=0o700, exist_ok=True)
        previous = current_snapshot(root)
        work = Path(tempfile.mkdtemp(prefix="snapshot-", dir=snapshots))
        link = root / (".current-" + uuid.uuid4().hex)
        try:
            destination = work / "repo"
            destination.mkdir()
            (work / "metadata").mkdir()
            expected = collect(staging, apps, destination, inspector)
            if not expected:
                raise RepositoryError("No approved APKs")
            if (skip_unchanged and previous is not None
                    and snapshot_matches(snapshots / previous, state, expected)):
                shutil.rmtree(work)
                return root / "current"
            builder(work, state, root / "signing", expected)
            approved = [v for versions in expected.values() for v in versions.values()]
            if {p.name for p in destination.glob("*.apk")} != {v[0] for v in approved}:
                raise RepositoryError("Unexpected APK set after indexing")
            for name, digest, size, _ in approved:
                path = destination / name
                if path.stat().st_size != size or sha256_file(path) != digest:
                    raise RepositoryError("APK modified during indexing")
            atomic_json(work / "snapshot.json", {"fingerprint": state["fingerprint"],
                                                  "previous": previous, "packages": expected})
            # Switch only after the entire new snapshot is ready.
            link.symlink_to(work.relative_to(root) / "repo", target_is_directory=True)
            os.replace(link, root / "current")
            return root / "current"
        except BaseException:
            if not (root / "current").is_symlink() or (root / "current").readlink() != work.relative_to(root) / "repo":
                shutil.rmtree(work)
            raise
        finally:
            link.unlink(missing_ok=True)
