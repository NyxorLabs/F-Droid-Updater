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
