"""Offline migration rehearsal. Never modifies the legacy repository."""
import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import tempfile
import uuid

import yaml

from .apk import inspect_apk, validate_policy, atomic_json
from .repository import (RepositoryError, command, key_fingerprint, locked,
                         read_object, valid_url, verify_index, check_index, read_signed_index)
from .staging import sha256_file
from .onboarding import connection_files, write_connection

APK_NAME = r"[A-Za-z0-9][A-Za-z0-9_.+-]*\.apk"
HEX = r"[0-9a-f]{64}"
PUBLIC_INDEX = {"entry.jar", "index-v2.json", "index-v1.jar", "index.jar",
                "index.xml", "index-v1.json", "entry.json"}
IMAGE_SUFFIX = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
LEGACY_HELPERS = {"repo-link.txt", "add-repo.png"}


def credentials(directory):
    data = read_object(directory / "migration.json")
    fields = {"fingerprint", "repo_url", "alias", "store_password", "key_password"}
    if set(data) != fields or any(not isinstance(data[k], str) or not data[k] for k in fields):
        raise RepositoryError("Invalid migration credentials fields")
    if not re.fullmatch(HEX, data["fingerprint"]) or not valid_url(data["repo_url"]):
        raise RepositoryError("Expected trusted lowercase SHA-256 fingerprint and HTTPS repo URL")
    key = directory / "repo.keystore"
    if key.is_symlink() or not key.is_file():
        raise RepositoryError("Missing original repo.keystore")
    return data, key


def signed_json(path, fingerprint, deprecated=False):
    return read_signed_index(path, fingerprint, legacy=deprecated)


def inventory(index, url, auxiliary=None, *, allow_empty=False):
    """Normalize signed v1 package records to the exact expected v2 file set."""
    try:
        if index["repo"]["address"] != url:
            raise RepositoryError("Legacy signed repository URL differs")
        packages = index["packages"]
        if not isinstance(packages, dict) or (not packages and not allow_empty):
            raise RepositoryError("Empty legacy package set")
        result = {}
        names = set()
        for app_id, versions in packages.items():
            if not isinstance(versions, list) or not versions:
                raise RepositoryError("Invalid signed legacy versions")
            # Old fdroidserver also indexed two public onboarding files as
            # SHA-256-named generic packages without an Android versionCode.
            # Only these exact filenames may be separated from APK inventory.
            if auxiliary is not None and re.fullmatch(HEX, app_id):
                item = versions[0]
                name = item.get("apkName")
                digest = item.get("hash")
                size = item.get("size")
                code = item.get("versionCode", 0)
                if (len(versions) != 1 or name not in LEGACY_HELPERS
                        or name in names or digest != app_id
                        or item.get("packageName") != app_id
                        or item.get("hashType", "sha256") != "sha256"
                        or type(size) is not int or size <= 0
                        or type(code) is not int or code != 0
                        or item.get("signer") or item.get("sig")):
                    raise RepositoryError("Unsupported signed legacy non-APK record")
                names.add(name)
                auxiliary[app_id] = {digest: (name, digest, size, 0)}
                continue
            codes = set()
            records = {}
            for item in versions:
                name, digest, size, code = (item["apkName"], item["hash"], item["size"], item["versionCode"])
                if (not isinstance(name, str) or not re.fullmatch(APK_NAME, name)
                        or not isinstance(digest, str) or not re.fullmatch(HEX, digest)
                        or type(size) is not int or size <= 0 or type(code) is not int
                        or not 1 <= code <= 2100000000 or name in names
                        or code in codes or digest in records
                        or item.get("hashType", "sha256") != "sha256"
                        or item.get("packageName", app_id) != app_id):
                    raise RepositoryError("Unsupported or ambiguous signed legacy APK record")
                names.add(name)
                codes.add(code)
                records[digest] = (name, digest, size, code)
            result[app_id] = records
        if not result and not allow_empty:
            raise RepositoryError("No Android APKs in signed legacy index")
        return result
    except (KeyError, TypeError, AttributeError):
        raise RepositoryError("Malformed signed legacy index") from None


def audit(source, secret_dir, apps, work, require_pins=False,
          reader=signed_json, inspector=inspect_apk, fingerprint_reader=key_fingerprint):
    source, secret_dir = Path(source), Path(secret_dir)
    data, key = credentials(secret_dir)
    actual = fingerprint_reader(work, key, data["alias"], data["store_password"])
    if actual != data["fingerprint"]:
        raise RepositoryError("Original keystore certificate does not match trusted fingerprint")
    repo = source / "repo"
    if repo.is_symlink() or not repo.is_dir():
        raise RepositoryError("Missing legacy repo directory")
    archive = source / "archive"
    if archive.exists() and (archive.is_symlink() or any(archive.rglob("*.apk"))):
        raise RepositoryError("Nonempty legacy APK archive requires a separate migration")
    signed = reader(repo / "index-v1.jar", data["fingerprint"], deprecated=True)
    auxiliary = {}
    expected = inventory(signed, data["repo_url"], auxiliary)
    if (repo / "entry.jar").exists() or (repo / "index-v2.json").exists():
        entry = reader(repo / "entry.jar", data["fingerprint"])
        v2 = repo / "index-v2.json"
        if (entry.get("index", {}).get("name") != "/index-v2.json"
                or entry.get("index", {}).get("sha256") != sha256_file(v2)):
            raise RepositoryError("Legacy signed entry does not authenticate index-v2")
        v2_data = read_object(v2)
        if v2_data.get("repo", {}).get("address") != data["repo_url"]:
            raise RepositoryError("Legacy v2 repository URL differs")
        # The authenticated v2 index must match *both* APKs and known helpers.
        check_index(v2_data, {**expected, **auxiliary})
    helper_report = {}
    for versions in auxiliary.values():
        for name, digest, size, _ in versions.values():
            path = repo / name
            if (path.is_symlink() or not path.is_file() or path.stat().st_size != size
                    or sha256_file(path) != digest):
                raise RepositoryError(f"Legacy helper differs from signed index: {name}")
            helper_report[name] = {"sha256": digest, "size": size}
    configured = {app.id: app for app in apps}
    if set(expected) - set(configured):
        raise RepositoryError("Legacy contains APKs missing from application configuration")
    if {p.name for p in repo.glob("*.apk")} != {v[0] for vv in expected.values() for v in vv.values()}:
        raise RepositoryError("Unindexed or missing legacy APKs")
    observed = {}
    for package, versions in expected.items():
        app = configured[package]
        for name, digest, size, code in versions.values():
            path = repo / name
            if (path.is_symlink() or not path.is_file() or path.stat().st_size != size
                    or sha256_file(path) != digest):
                raise RepositoryError(f"{package}: legacy APK differs from signed index")
            info = inspector(path)
            if info.package != package or info.version_code != code or sha256_file(path) != digest:
                raise RepositoryError(f"{package}: APK metadata differs from signed index")
            if package in observed and observed[package] != info.signer_sha256:
                raise RepositoryError(f"{package}: legacy versions have different signer certificates")
            observed[package] = info.signer_sha256
            if require_pins or app.signer_sha256:
                validate_policy(app, info, digest)
    report = {"repo_url": data["repo_url"], "fingerprint": actual,
              "public_helpers": helper_report,
              "applications": {p: {"versions": len(v), "max_version_code": max(x[3] for x in v.values()),
                                   "observed_signer_sha256": observed[p],
                                   "pin_configured": bool(configured[p].signer_sha256)}
                               for p, v in expected.items()}}
    return report, expected, signed["repo"]


def safe_copy_tree(source, destination):
    """Copy only ordinary files and directories, without following symlinks."""
    if not source.exists():
        return
    if source.is_symlink() or not source.is_dir():
        raise RepositoryError("Unsafe metadata directory")
    destination.mkdir(parents=True, exist_ok=True)
    for path in source.iterdir():
        mode = path.lstat().st_mode
        target = destination / path.name
        if stat.S_ISDIR(mode):
            safe_copy_tree(path, target)
        elif stat.S_ISREG(mode):
            shutil.copyfile(path, target)
        else:
            raise RepositoryError("Unsupported symlink or special file in metadata")


def public_asset(relative, packages, approved):
    parts = relative.parts
    if len(parts) == 1:
        return parts[0] in PUBLIC_INDEX or parts[0] in approved
    if any(not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.+-]*", part) for part in parts):
        return False
    if re.fullmatch(r"icons(?:-[0-9]+)?", parts[0]):
        return relative.suffix.lower() in IMAGE_SUFFIX
    if parts[0] in packages:
        return relative.suffix.lower() in IMAGE_SUFFIX
    if parts[0] == "diff":
        return relative.suffix == ".json"
    return False


def export_public(repo, destination, expected):
    approved = {v[0] for versions in expected.values() for v in versions.values()}
    destination.mkdir(mode=0o755)
    for path in repo.rglob("*"):
        relative = path.relative_to(repo)
        if path.is_symlink():
            raise RepositoryError("Symlink in generated repository")
        if not path.is_file() or not public_asset(relative, expected, approved):
            continue
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o755)
        shutil.copyfile(path, target)
        target.chmod(0o644)
    for name in approved | {"entry.jar", "index-v2.json", "index-v1.jar"}:
        if not (destination / name).is_file():
            raise RepositoryError("Incomplete public export")


def verify_repo_icon(repo, index):
    """Authenticate the repository icon referenced by the signed v2 index."""
    icons = index.get("repo", {}).get("icon")
    if not isinstance(icons, dict) or not icons:
        raise RepositoryError("Missing signed repository icon")
    for item in icons.values():
        if not isinstance(item, dict):
            raise RepositoryError("Invalid signed repository icon")
        name, digest, size = item.get("name"), item.get("sha256"), item.get("size")
        if (not isinstance(name, str) or not re.fullmatch(r"/icons/[A-Za-z0-9][A-Za-z0-9_.+-]*\.png", name)
                or not isinstance(digest, str) or not re.fullmatch(HEX, digest)
                or type(size) is not int or size <= 0):
            raise RepositoryError("Invalid signed repository icon")
        path = repo / name[1:]
        if (path.parent.is_symlink() or path.is_symlink() or not path.is_file()
                or path.stat().st_size != size or sha256_file(path) != digest):
            raise RepositoryError("Repository icon differs from signed index")


def generate(work, secret_dir, legacy, expected, *, allow_empty=False, resolve_app_icons=False,
             repo_url=None):
    data, key = credentials(secret_dir)
    if repo_url is not None:
        if not isinstance(repo_url, str) or not valid_url(repo_url):
            raise RepositoryError("Invalid signed repository URL")
        data = dict(data, repo_url=repo_url)
    config = {"repo_url": data["repo_url"], "repo_name": legacy.get("name", "F-Droid"),
              "repo_description": legacy.get("description", "F-Droid repository"),
              "repo_icon": "icon.png", "archive_older": 0, "keystore": str(key),
              "repo_keyalias": data["alias"], "keystorepass": data["store_password"],
              "keypass": data["key_password"], "aapt": "/usr/bin/aapt",
              "apksigner": "/usr/bin/apksigner", "jarsigner": "/usr/bin/jarsigner",
              "keytool": "/usr/bin/keytool"}
    path = work / "config.yml"
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            yaml.safe_dump(config, handle)
        if resolve_app_icons:
            command([sys.executable, str(Path(__file__).with_name("fdroid_icons.py")),
                     "--create-metadata"], work)
        else:
            command(["fdroid", "update", "--create-metadata"], work)
    finally:
        path.unlink(missing_ok=True)
    repo = work / "repo"
    verify_index(repo, data, expected)
    verify_repo_icon(repo, read_object(repo / "index-v2.json"))
    # Verify both compatibility and modern index, not just file existence.
    if inventory(signed_json(repo / "index-v1.jar", data["fingerprint"], deprecated=True),
                 data["repo_url"], allow_empty=allow_empty) != expected:
        raise RepositoryError("New v1 index differs from legacy inventory")
    for versions in expected.values():
        for name, digest, size, _ in versions.values():
            path = repo / name
            if path.stat().st_size != size or sha256_file(path) != digest:
                raise RepositoryError("APK modified during migration indexing")


def disjoint(*paths):
    resolved = [Path(p).resolve() for p in paths]
    for i, first in enumerate(resolved):
        for other in resolved[i + 1:]:
            if first == other or first.is_relative_to(other) or other.is_relative_to(first):
                raise RepositoryError("Migration source, secrets, private and public roots must be separate")
    return resolved


def prepare(source, secret_dir, private, public, apps, auditor=audit, generator=generate):
    source, secret_dir, private, public = disjoint(source, secret_dir, private, public)
    private.mkdir(mode=0o700, parents=True, exist_ok=True)
    public.mkdir(mode=0o755, parents=True, exist_ok=True)
    with locked(private):
        if ((private / "published-floor.json").exists()
                or (private / "published-floor.json").is_symlink()
                or (public / "current").exists() or (public / "current").is_symlink()):
            raise RepositoryError("Preview updates already initialized; refusing to restore legacy snapshot")
        # Both roots must be explicitly new or owned by this migration utility.
        for root, marker in [(private, ".migration-private"), (public, ".migration-public")]:
            if (root / marker).is_file():
                if (root / marker).read_text() != "migration-rehearsal\n":
                    raise RepositoryError("Unknown migration root marker")
            else:
                if any(p.name != ".lock" for p in root.iterdir()):
                    raise RepositoryError("Refusing to overwrite an unmanaged migration root")
                (root / marker).write_text("migration-rehearsal\n")
        current = public / "current"
        if current.exists() and not current.is_symlink():
            raise RepositoryError("Refusing to overwrite unmanaged public current")
        work = Path(tempfile.mkdtemp(prefix="candidate-", dir=private))
        temp_export = None
        link = public / (".next-" + uuid.uuid4().hex)
        try:
            report, expected, legacy = auditor(source, secret_dir, apps, work, require_pins=True)
            repo = work / "repo"
            repo.mkdir()
            safe_copy_tree(source / "metadata", work / "metadata")
            (work / "metadata").mkdir(exist_ok=True)
            for versions in expected.values():
                for name, digest, size, _ in versions.values():
                    shutil.copyfile(source / "repo" / name, repo / name)
                    if sha256_file(repo / name) != digest:
                        raise RepositoryError("Legacy APK changed during copy")
            # Preserve public images from the existing repository. Keys/configs are not copied.
            for path in (source / "repo").rglob("*"):
                rel = path.relative_to(source / "repo")
                if path.is_symlink():
                    raise RepositoryError("Symlink in legacy repository")
                if path.is_file() and len(rel.parts) > 1 and public_asset(rel, expected, set()) and path.suffix.lower() in IMAGE_SUFFIX:
                    target = repo / rel
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(path, target)
            icon = legacy.get("icon")
            if not isinstance(icon, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.+-]*\.png", icon):
                raise RepositoryError("Legacy repo icon missing or unsupported")
            icon_path = source / "repo" / "icons" / icon
            if icon_path.is_symlink() or not icon_path.is_file():
                raise RepositoryError("Legacy repo icon missing")
            shutil.copyfile(icon_path, work / "icon.png")
            generator(work, secret_dir, legacy, expected)
            snapshots = public / "snapshots"
            snapshots.mkdir(mode=0o755, exist_ok=True)
            temp_export = snapshots / ("candidate-" + uuid.uuid4().hex)
            export_public(repo, temp_export, expected)
            # Copy helpers AFTER fdroid update so they cannot become packages again.
            for name, item in report.get("public_helpers", {}).items():
                if name not in LEGACY_HELPERS:
                    raise RepositoryError("Unexpected public helper")
                source_file = source / "repo" / name
                target = temp_export / name
                if source_file.is_symlink() or not source_file.is_file() or target.exists():
                    raise RepositoryError("Unsafe public helper path")
                shutil.copyfile(source_file, target)
                if target.stat().st_size != item["size"] or sha256_file(target) != item["sha256"]:
                    raise RepositoryError("Legacy helper changed during copy")
                target.chmod(0o644)
            if not report.get("public_helpers"):
                data, _ = credentials(secret_dir)
                write_connection(temp_export, connection_files(data))
            atomic_json(work / "migration-report.json", report)
            link.symlink_to(temp_export.relative_to(public), target_is_directory=True)
            # Establish the trusted floor on first preparation. A failed
            # publication must not permit silently recreating an older floor.
            data, _ = credentials(secret_dir)
            atomic_json(private / "published-floor.json", {
                "fingerprint": data["fingerprint"],
                "packages": {p: max(v.values(), key=lambda record: record[3])
                             for p, v in expected.items()}})
            os.replace(link, current)
            return report
        except BaseException:
            if temp_export is not None and temp_export.exists():
                if not current.is_symlink() or current.readlink() != temp_export.relative_to(public):
                    shutil.rmtree(temp_export)
            shutil.rmtree(work)
            raise
        finally:
            link.unlink(missing_ok=True)
