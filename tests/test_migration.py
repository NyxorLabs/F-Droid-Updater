from copy import deepcopy
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from updater.apk import ApkInfo
from updater.config import load_config
from updater.migration import audit, disjoint, export_public, inventory, prepare
from updater.repository import RepositoryError

APP = replace(load_config(Path(__file__).resolve().parents[1] / "apps.example.yml")[0],
              signer_sha256="a" * 64)
DATA = b"old APK fixture"
DIGEST = hashlib.sha256(DATA).hexdigest()
FINGERPRINT = "b" * 64
URL = "https://example.invalid/fdroid/repo"
NAME = "v2rayNG_2.4.3-fdroid_arm64-v8a.apk"
INDEX = {"repo": {"address": URL, "name": "Legacy", "icon": "legacy.png"},
         "packages": {APP.id: [{"apkName": NAME, "hash": DIGEST, "size": len(DATA),
                                "versionCode": 243, "packageName": APP.id}]}}
EXPECTED = {APP.id: {DIGEST: (NAME, DIGEST, len(DATA), 243)}}


class MigrationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.source, self.secrets, self.private, self.public = [
            base / name for name in ("source", "secrets", "private", "public")]
        (self.source / "repo" / "icons").mkdir(parents=True)
        (self.source / "repo" / NAME).write_bytes(DATA)
        (self.source / "repo" / "icons" / "legacy.png").write_bytes(b"icon")
        (self.source / "metadata").mkdir()
        (self.source / "metadata" / f"{APP.id}.yml").write_text("Name: Legacy\n")
        self.secrets.mkdir()
        (self.secrets / "repo.keystore").write_bytes(b"private")
        (self.secrets / "migration.json").write_text(json.dumps({
            "repo_url": URL, "fingerprint": FINGERPRINT, "alias": "test",
            "store_password": "secret", "key_password": "secret"}))

    def audit(self, *args, **kwargs):
        return audit(*args, **kwargs, reader=lambda *a, **k: INDEX,
                     inspector=lambda p: ApkInfo(APP.id, 243, "2.4.3", APP.signer_sha256),
                     fingerprint_reader=lambda *a: FINGERPRINT)

    def generator(self, work, *args):
        for name in ("entry.jar", "index-v1.jar", "index-v2.json"):
            (work / "repo" / name).write_bytes(b"mock index")
        (work / "repo" / "private.key").write_bytes(b"must not export")

    def prepare(self, generator=None):
        return prepare(self.source, self.secrets, self.private, self.public, [APP],
                       self.audit, generator or self.generator)

    def test_inventory(self):
        self.assertEqual(inventory(INDEX, URL), EXPECTED)
        with self.assertRaises(RepositoryError):
            inventory(INDEX, "https://other.invalid/repo")

    def test_audit_and_preserve_original(self):
        report, expected, _ = self.audit(self.source, self.secrets, [APP], self.source)
        self.assertEqual(expected, EXPECTED)
        self.assertEqual(report["applications"][APP.id]["max_version_code"], 243)
        self.assertEqual((self.source / "repo" / NAME).read_bytes(), DATA)

    def test_wrong_key_refused(self):
        with self.assertRaises(RepositoryError):
            audit(self.source, self.secrets, [APP], self.source,
                  fingerprint_reader=lambda *a: "c" * 64)

    def test_tampering_and_unindexed_apk_refused(self):
        (self.source / "repo" / NAME).write_bytes(b"wrong")
        with self.assertRaises(RepositoryError):
            self.audit(self.source, self.secrets, [APP], self.source)
        (self.source / "repo" / NAME).write_bytes(DATA)
        (self.source / "repo" / "unknown.apk").touch()
        with self.assertRaises(RepositoryError):
            self.audit(self.source, self.secrets, [APP], self.source)

    def test_unconfigured_legacy_package_refused(self):
        with self.assertRaises(RepositoryError):
            self.audit(self.source, self.secrets, [], self.source)

    def test_prepare_public_only(self):
        self.prepare()
        current = self.public / "current"
        self.assertEqual((current / NAME).read_bytes(), DATA)
        self.assertFalse((current / "private.key").exists())
        self.assertFalse(list(self.public.rglob("repo.keystore")))
        self.assertEqual(json.loads((self.private / "published-floor.json").read_text())["packages"][APP.id], list(EXPECTED[APP.id][DIGEST]))
        self.assertTrue(list(self.private.rglob(f"{APP.id}.yml")))
        self.assertEqual((self.secrets / "repo.keystore").read_bytes(), b"private")

    def test_failed_prepare_preserves_previous(self):
        self.prepare()
        current = self.public / "current"
        previous = current.readlink()
        def fail(*args):
            raise RepositoryError("index failed")
        with self.assertRaises(RepositoryError):
            self.prepare(fail)
        self.assertEqual(current.readlink(), previous)

    def test_unmanaged_root_refused(self):
        self.public.mkdir()
        (self.public / "existing").touch()
        with self.assertRaises(RepositoryError):
            self.prepare()
        self.assertTrue((self.public / "existing").exists())

    def test_source_overlap_refused(self):
        with self.assertRaises(RepositoryError):
            disjoint(self.source, self.source / "candidate", self.private, self.public)

    def test_metadata_symlink_refused(self):
        (self.source / "metadata" / "bad").symlink_to(self.secrets / "repo.keystore")
        with self.assertRaises(RepositoryError):
            self.prepare()


    def helper_indexes(self):
        v1 = deepcopy(INDEX)
        v2 = {"repo": {"address": URL}, "packages": {APP.id: {
            "versions": {DIGEST: {"file": {"name": "/" + NAME, "sha256": DIGEST,
                                           "size": len(DATA)},
                                  "manifest": {"versionCode": 243}}}}}}
        for name, data in [("repo-link.txt", b"repo link"), ("add-repo.png", b"QR image")]:
            digest = hashlib.sha256(data).hexdigest()
            (self.source / "repo" / name).write_bytes(data)
            v1["packages"][digest] = [{"apkName": name, "hash": digest,
                "hashType": "sha256", "size": len(data), "packageName": digest,
                "versionName": digest[:7]}]
            v2["packages"][digest] = {"versions": {digest: {"file": {
                "name": "/" + name, "sha256": digest, "size": len(data)},
                "manifest": {"versionCode": 0}}}}
        return v1, v2

    def audit_indexes(self, v1, v2, *args, **kwargs):
        path = self.source / "repo" / "index-v2.json"
        path.write_text(json.dumps(v2))
        def reader(pathname, *a, **k):
            if pathname.name == "index-v1.jar":
                return v1
            return {"index": {"name": "/index-v2.json",
                              "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}}
        return audit(*args, **kwargs, reader=reader,
                     inspector=lambda p: ApkInfo(APP.id, 243, "2.4.3", APP.signer_sha256),
                     fingerprint_reader=lambda *a: FINGERPRINT)

    def test_helpers_verified_in_both_indexes_and_exported_after_indexing(self):
        v1, v2 = self.helper_indexes()
        def auditor(*args, **kwargs):
            return self.audit_indexes(v1, v2, *args, **kwargs)
        def generator(work, *args):
            self.assertFalse((work / "repo" / "repo-link.txt").exists())
            self.assertFalse((work / "repo" / "add-repo.png").exists())
            self.generator(work, *args)
        report = prepare(self.source, self.secrets, self.private, self.public,
                         [APP], auditor, generator)
        self.assertEqual(set(report["applications"]), {APP.id})
        self.assertEqual(set(report["public_helpers"]), {"repo-link.txt", "add-repo.png"})
        for name in report["public_helpers"]:
            self.assertEqual((self.public / "current" / name).read_bytes(),
                             (self.source / "repo" / name).read_bytes())

    def test_helper_tampering_blocks_audit(self):
        v1, v2 = self.helper_indexes()
        (self.source / "repo" / "add-repo.png").write_bytes(b"bad")
        with self.assertRaises(RepositoryError):
            self.audit_indexes(v1, v2, self.source, self.secrets, [APP], self.source)

    def test_helper_v2_mismatch_blocks_audit(self):
        v1, v2 = self.helper_indexes()
        key = next(k for k in v2["packages"] if k != APP.id)
        v2["packages"].pop(key)
        with self.assertRaises(RepositoryError):
            self.audit_indexes(v1, v2, self.source, self.secrets, [APP], self.source)

    def test_unknown_non_apk_and_fake_apk_not_ignored(self):
        v1, _ = self.helper_indexes()
        key = next(k for k in v1["packages"] if k != APP.id)
        for name in ("config.yml", "other.apk"):
            bad = deepcopy(v1)
            bad["packages"][key][0]["apkName"] = name
            with self.assertRaises(RepositoryError):
                inventory(bad, URL, {})
        bad = deepcopy(v1)
        del bad["packages"][APP.id][0]["versionCode"]
        with self.assertRaises(RepositoryError):
            inventory(bad, URL, {})

    def test_generated_index_must_not_include_helpers(self):
        v1, _ = self.helper_indexes()
        with self.assertRaises(RepositoryError):
            inventory(v1, URL)
