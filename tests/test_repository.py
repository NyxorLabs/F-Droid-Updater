from dataclasses import replace
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from updater.apk import ApkInfo
from updater.config import load_config
from updater.repository import RepositoryError, check_index, init_test, publish_test, valid_url

APP = replace(load_config(Path(__file__).resolve().parents[1] / "apps.example.yml")[1],
              signer_sha256="a" * 64)
DATA = b"fixture apk"
DIGEST = hashlib.sha256(DATA).hexdigest()
NAME = "Lagrange-2.2.0.apk"
INFO = ApkInfo(APP.id, 32, "2.2.0", APP.signer_sha256)


def dump(path, payload):
    path.write_text(json.dumps(payload), encoding="utf-8")


class RepositoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        base = Path(self.temp.name)
        self.root, self.staging = base / "test", base / "staging"
        self.root.mkdir()
        dump(self.root / "test-only.json", {"purpose": "development-test-only",
              "url": "https://example.invalid/fdroid/repo", "fingerprint": "b" * 64})
        self.directory = self.staging / APP.id / "1"
        self.directory.mkdir(parents=True)
        self.apk = self.directory / NAME
        self.apk.write_bytes(DATA)
        self.ledger = dict(package=APP.id, version_code=32, version_name="2.2.0",
                           signer_sha256=APP.signer_sha256, sha256=DIGEST,
                           repository=APP.repository, asset_id=1, tag="v2.2.0")
        dump(self.directory.parent / "accepted.json", self.ledger)
        dump(self.directory / "verification.json", dict(self.ledger, status="accepted"))
        dump(self.directory / "receipt.json", dict(name=NAME, size=len(DATA), sha256=DIGEST,
             repository=APP.repository, asset_id=1, tag="v2.2.0", upstream_sha256=DIGEST))

    def publish(self, builder=lambda *args: None):
        return publish_test(self.root, self.staging, [APP], lambda _: INFO, builder)

    def test_snapshot_and_original_bytes(self):
        current = self.publish()
        self.assertEqual((current / f"{APP.id}_32.apk").read_bytes(), DATA)
        self.assertEqual(self.apk.read_bytes(), DATA)
        self.assertTrue(current.is_symlink())

    def test_failed_build_preserves_current(self):
        current = self.publish()
        previous = current.readlink()
        def fail(*args):
            raise RepositoryError("fake index failure")
        with self.assertRaises(RepositoryError):
            self.publish(fail)
        self.assertEqual(current.readlink(), previous)
        self.assertEqual(len(list((self.root / "snapshots").iterdir())), 1)

    def test_quarantined_refused(self):
        dump(self.directory / "verification.json", dict(self.ledger, status="quarantined"))
        with self.assertRaises(RepositoryError):
            self.publish()
        self.assertFalse((self.root / "current").exists())

    def test_tampered_refused(self):
        self.apk.write_bytes(b"x" * len(DATA))
        with self.assertRaises(RepositoryError):
            self.publish()

    def test_builder_cannot_modify_apk(self):
        def modify(work, *args):
            (work / "repo" / f"{APP.id}_32.apk").write_bytes(b"x" * len(DATA))
        with self.assertRaises(RepositoryError):
            self.publish(modify)

    def test_existing_repository_refused(self):
        other = self.root.parent / "production"
        other.mkdir()
        (other / "config.yml").touch()
        with self.assertRaises(RepositoryError):
            init_test(other)
        with self.assertRaises(RepositoryError):
            publish_test(other, self.staging, [APP])
        self.assertFalse((other / "test-only.json").exists())

    def test_same_directory_refused(self):
        with self.assertRaises(RepositoryError):
            publish_test(self.root, self.root, [APP])

    def test_index_exact_match(self):
        name = f"{APP.id}_32.apk"
        expected = {APP.id: {DIGEST: (name, DIGEST, len(DATA), 32)}}
        version = {"file": {"name": "/" + name, "sha256": DIGEST, "size": len(DATA)},
                   "manifest": {"versionCode": 32}}
        index = {"packages": {APP.id: {"versions": {DIGEST: version}}}}
        check_index(index, expected)
        version["file"]["size"] = 0
        with self.assertRaises(RepositoryError):
            check_index(index, expected)

    def test_url(self):
        self.assertTrue(valid_url("https://test.example/fdroid/repo"))
        for url in ["http://test.example/repo", "https://user:test@example/repo",
                    "https://example/repo?a=1", "https://example/fdroid"]:
            self.assertFalse(valid_url(url))
