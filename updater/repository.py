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
from urllib.parse import urlsplit
import uuid

import yaml

from .apk import atomic_json, inspect_apk, validate_policy, VerificationError
from .staging import sha256_file

MARKER = "test-only.json"
ALIAS = "fdroid-test"
DEFAULT_URL = "https://example.invalid/fdroid/repo"


class RepositoryError(RuntimeError):
    """Test repository operation failed safely."""


def command(args, cwd, password=None, binary=False):
    # Do not expose GitHub credentials or private keys in process arguments/logs.
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"),
           "HOME": str(cwd), "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8"}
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


def create_key(directory, alias, password):
    key = directory / "keystore.p12"
    command(["keytool", "-genkeypair", "-keystore", str(key),
             "-storetype", "PKCS12", "-alias", alias, "-keyalg", "RSA",
             "-keysize", "3072", "-validity", "10000", "-dname", "CN=F-Droid test only",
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


def collect(staging, apps, destination, inspector=inspect_apk):
    """Revalidate bytes and policy while holding the staging writer lock."""
    expected = {}
    if not staging.is_dir():
        raise RepositoryError("Staging directory is missing")
    with locked(staging):
        for app in apps:
            ledger = read_object(staging / app.id / "accepted.json")
            asset_id = ledger.get("asset_id")
            if type(asset_id) is not int or asset_id <= 0 or ledger.get("repository") != app.repository:
                raise RepositoryError(f"{app.id}: invalid acceptance ledger")
            directory = staging / app.id / str(asset_id)
            receipt = read_object(directory / "receipt.json")
            decision = read_object(directory / "verification.json")
            name = receipt.get("name")
            digest = ledger.get("sha256")
            if (not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.+-]*\.apk", name)
                    or not re.fullmatch(app.asset_pattern, name)
                    or not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest)
                    or decision.get("status") != "accepted"
                    or any(decision.get(k) != v for k, v in ledger.items())
                    or receipt.get("sha256") != digest
                    or receipt.get("asset_id") != asset_id
                    or receipt.get("repository") != app.repository
                    or receipt.get("tag") != ledger.get("tag")
                    or receipt.get("upstream_sha256") not in (None, digest)):
                raise RepositoryError(f"{app.id}: acceptance/receipt mismatch")
            source = directory / name
            if (source.is_symlink() or not source.is_file()
                    or source.stat().st_size != receipt.get("size")):
                raise RepositoryError(f"{app.id}: staged APK missing or changed")
            code = ledger.get("version_code")
            if type(code) is not int or not 1 <= code <= 2100000000:
                raise RepositoryError(f"{app.id}: invalid versionCode")
            target = destination / f"{app.id}_{code}.apk"
            with source.open("rb") as reader, target.open("xb") as writer:
                shutil.copyfileobj(reader, writer, 1024 * 1024)
            if sha256_file(target) != digest:
                raise RepositoryError(f"{app.id}: APK bytes changed")
            info = inspector(target)
            validate_policy(app, info, digest, ledger)
            if (info.version_code != code or info.version_name != ledger.get("version_name")
                    or sha256_file(target) != digest):
                raise RepositoryError(f"{app.id}: APK no longer matches acceptance")
            expected[app.id] = (target.name, digest, target.stat().st_size, code)
    return expected


def check_index(index, expected):
    packages = index.get("packages")
    if not isinstance(packages, dict) or set(packages) != set(expected):
        raise RepositoryError("Index package IDs do not match approved APKs")
    for package, (name, digest, size, code) in expected.items():
        try:
            versions = packages[package]["versions"]
            if set(versions) != {digest}:
                raise RepositoryError("Index contains unexpected versions")
            item = versions[digest]
            entry = item["file"]
            if (entry["name"] != "/" + name or entry["sha256"] != digest
                    or entry["size"] != size or item["manifest"]["versionCode"] != code):
                raise RepositoryError("Index APK metadata differs from approved bytes")
        except (KeyError, TypeError):
            raise RepositoryError("Malformed F-Droid index") from None


def build_index(work, state, signing, expected):
    from PIL import Image
    from fdroidserver import common, index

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
    repo = work / "repo"
    # Use F-Droid's own verification and pin the expected test repo certificate.
    original = common.config
    try:
        common.config = {"jarsigner": "/usr/bin/jarsigner"}
        signed, _, _ = index.get_index_from_jar(str(repo / "entry.jar"),
                                                 fingerprint=state["fingerprint"])
    except Exception:
        raise RepositoryError("Signed F-Droid entry.jar verification failed") from None
    finally:
        common.config = original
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


def publish_test(root, staging, apps, inspector=inspect_apk, builder=build_index):
    root, staging = Path(root).resolve(), Path(staging).resolve()
    if root == staging or root.is_relative_to(staging) or staging.is_relative_to(root):
        raise RepositoryError("Staging and test repository must be separate")
    # Check before creating anything; never initialize or alter a production directory.
    state = load_test(root)
    with locked(root):
        snapshots = root / "snapshots"
        snapshots.mkdir(mode=0o700, exist_ok=True)
        work = Path(tempfile.mkdtemp(prefix="snapshot-", dir=snapshots))
        link = root / (".current-" + uuid.uuid4().hex)
        try:
            destination = work / "repo"
            destination.mkdir()
            (work / "metadata").mkdir()
            expected = collect(staging, apps, destination, inspector)
            if not expected:
                raise RepositoryError("No approved APKs")
            builder(work, state, root / "signing", expected)
            if {p.name for p in destination.glob("*.apk")} != {v[0] for v in expected.values()}:
                raise RepositoryError("Unexpected APK set after indexing")
            for name, digest, size, _ in expected.values():
                path = destination / name
                if path.stat().st_size != size or sha256_file(path) != digest:
                    raise RepositoryError("APK modified during indexing")
            # Switch only after the entire new snapshot is ready.
            link.symlink_to(work.relative_to(root) / "repo", target_is_directory=True)
            os.replace(link, root / "current")
            return root / "current"
        except BaseException:
            shutil.rmtree(work)
            raise
        finally:
            link.unlink(missing_ok=True)
