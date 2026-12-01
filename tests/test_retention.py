from dataclasses import replace
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from updater.apk import ApkInfo
from updater.config import load_config
from updater.repository import RepositoryError, prune_test, publish_test

APP = replace(load_config(Path(__file__).resolve().parents[1] / "apps.example.yml")[1],
              signer_sha256="a" * 64, keep_versions=2)


def dump(path, payload):
    path.write_text(json.dumps(payload), encoding="utf-8")


class RetentionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        self.root, self.staging = base / "test", base / "staging"
        self.root.mkdir()
        dump(self.root / "test-only.json", {"purpose": "development-test-only",
              "url": "https://example.invalid/fdroid/repo", "fingerprint": "b" * 64})
        self.appdir = self.staging / APP.id
        self.appdir.mkdir(parents=True)
        for asset_id, code in [(90, 8), (2, 9), (1, 10)]:
            self.add(asset_id, code, latest=(code == 10))

    def add(self, asset_id, code, latest=False, status="accepted", payload=None):
        directory = self.appdir / str(asset_id)
        directory.mkdir()
        data = str(code).encode() if payload is None else payload
        digest = hashlib.sha256(data).hexdigest()
        name = f"Lagrange-2.0.{code}.apk"
        (directory / name).write_bytes(data)
        ledger = dict(package=APP.id, version_code=code, version_name=f"2.0.{code}",
                      signer_sha256=APP.signer_sha256, sha256=digest, repository=APP.repository,
                      asset_id=asset_id, tag=f"v2.0.{code}")
        dump(directory / "verification.json", dict(ledger, status=status))
        dump(directory / "receipt.json", dict(name=name, size=len(data), sha256=digest,
             repository=APP.repository, asset_id=asset_id, tag=ledger["tag"], upstream_sha256=digest))
        if latest:
            dump(self.appdir / "accepted.json", ledger)
        return directory

    def inspect(self, path):
        code = int(path.read_bytes())
        return ApkInfo(APP.id, code, f"2.0.{code}", APP.signer_sha256)

    def publish(self, app=APP):
        return publish_test(self.root, self.staging, [app], self.inspect, lambda *args: None)

    def prune(self, apply=False, app=APP):
        return prune_test(self.root, self.staging, [app], apply=apply)

    def test_numeric_version_order_and_limit(self):
        current = self.publish()
        self.assertEqual({p.name for p in current.glob("*.apk")},
                         {f"{APP.id}_9.apk", f"{APP.id}_10.apk"})

    def test_per_app_setting(self):
        current = self.publish(replace(APP, keep_versions=3))
        self.assertEqual(len(list(current.glob("*.apk"))), 3)

    def test_quarantined_ignored(self):
        self.add(3, 11, status="quarantined")
        self.assertEqual(len(list(self.publish().glob("*.apk"))), 2)

    def test_conflicting_version_rejected(self):
        self.add(3, 9, payload=b"different")
        with self.assertRaises(RepositoryError):
            self.publish()

    def test_duplicate_identical_version_keeps_one(self):
        self.add(3, 10)
        self.assertEqual(len(list(self.publish().glob("*.apk"))), 2)

    def test_missing_latest_blocks(self):
        (self.appdir / "1" / "verification.json").unlink()
        with self.assertRaises(RepositoryError):
            self.publish()

    def test_prune_dry_run_and_apply_keep_previous(self):
        for _ in range(3):
            current = self.publish()
        previous = json.loads((current.resolve().parent / "snapshot.json").read_text())["previous"]
        plan = self.prune()
        self.assertEqual([kind for kind, _ in plan], ["snapshot", "staged"])
        self.assertTrue((self.appdir / "90").exists())
        self.assertEqual(self.prune(apply=True), plan)
        self.assertFalse((self.appdir / "90").exists())
        self.assertTrue((self.root / "snapshots" / previous).is_dir())
        self.assertTrue(current.exists())
        self.assertTrue((self.appdir / "accepted.json").is_file())
        self.assertEqual(self.prune(), [])

    def test_prune_blocks_unpublished_update_and_changed_policy(self):
        self.publish()
        with self.assertRaises(RepositoryError):
            self.prune(apply=True, app=replace(APP, keep_versions=1))
        self.add(4, 11, latest=True)
        with self.assertRaises(RepositoryError):
            self.prune(apply=True)
        self.assertTrue((self.appdir / "90").exists())

    def test_prune_leaves_unknown_and_quarantined(self):
        self.publish()
        quarantine = self.add(5, 7, status="quarantined")
        unknown = self.root / "snapshots" / "snapshot-unknown"
        unknown.mkdir()
        (self.appdir / "90" / "operator-note").touch()
        self.assertEqual(self.prune(apply=True), [])
        self.assertTrue(quarantine.is_dir())
        self.assertTrue(unknown.is_dir())
        self.assertTrue((self.appdir / "90").is_dir())

    def test_prune_rejects_tampered_current(self):
        current = self.publish()
        (current / f"{APP.id}_10.apk").write_bytes(b"xx")
        with self.assertRaises(RepositoryError):
            self.prune(apply=True)
        self.assertTrue((self.appdir / "90").exists())
