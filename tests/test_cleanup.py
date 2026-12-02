import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from updater.cleanup import prune_migrated, MIN_AGE
from updater.config import App
from updater.repository import RepositoryError
from updater.staging import sha256_file


class CleanupTests(unittest.TestCase):
    def test_dry_run_apply_and_protection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source, secrets, private, public, staging = [root / n for n in
                ("legacy", "keys", "private", "public", "staging")]
            for p in (source, secrets, private, public, staging):
                p.mkdir()
            (public / "snapshots").mkdir()
            (private / ".migration-private").write_text("migration-rehearsal\n")
            (public / ".migration-public").write_text("migration-rehearsal\n")
            app = App("com.example.app", "example/app", r".*\.apk", 2, "a"*64)
            now = 1000000
            records = {}
            snapshots = []
            for n in range(4):
                p = public / "snapshots" / ("candidate-" + f"{n:032x}")
                p.mkdir()
                apk = p / f"app-{n}.apk"
                apk.write_bytes(bytes([n]))
                digest = sha256_file(apk)
                records[p] = {app.id: {digest: (apk.name, digest, 1, n+1)}}
                (p / "index-v2.json").write_text(json.dumps({"repo":{"timestamp":(now-MIN_AGE-100+n)*1000}}))
                os.utime(p, (now-MIN_AGE-100+n, now-MIN_AGE-100+n))
                snapshots.append(p)
            (public / "current").symlink_to(snapshots[-1].relative_to(public))
            (private / "published-floor.json").write_text(json.dumps({
                "fingerprint":"f"*64, "packages":{app.id:next(iter(records[snapshots[-1]][app.id].values()))}}))
            cached = staging / app.id / "1"
            cached.mkdir(parents=True)
            apk = cached / "app-0.apk"
            apk.write_bytes(b"\x00")
            digest = sha256_file(apk)
            (cached / "receipt.json").write_text(json.dumps({
                "repository":app.repository, "asset_id":1, "name":apk.name,
                "sha256":digest, "size":1, "upstream_sha256":digest}))
            os.utime(cached, (now-MIN_AGE-100, now-MIN_AGE-100))
            unknown = staging / app.id / "99"
            unknown.mkdir()
            with patch("updater.cleanup.credentials", return_value=({"fingerprint":"f"*64}, None)), \
                 patch("updater.cleanup.verify_current", side_effect=lambda p,*_: records[p]):
                args = (source,secrets,private,public,staging,[app])
                plan = prune_migrated(*args, now=now)
                self.assertEqual({x["path"] for x in plan},{str(snapshots[0]),str(cached)})
                self.assertTrue(cached.exists())
                (snapshots[0]/"unknown.txt").write_text("do not remove")
                with self.assertRaises(RepositoryError):
                    prune_migrated(*args, apply=True, now=now)
                (snapshots[0]/"unknown.txt").unlink()
                # Directory mtime changed; signed timestamp still determines age.
                os.utime(snapshots[0], (now, now))
                index = snapshots[0] / "index-v2.json"
                valid = index.read_text()
                index.write_text(json.dumps({"repo":{"timestamp":(now+301)*1000}}))
                with self.assertRaises(RepositoryError):
                    prune_migrated(*args, apply=True, now=now)
                self.assertTrue(cached.exists())
                index.write_text(valid)
                self.assertEqual(prune_migrated(*args, apply=True, now=now),plan)
                self.assertFalse(cached.exists())
                self.assertFalse(snapshots[0].exists())
                self.assertTrue(all(p.exists() for p in snapshots[1:]))
                self.assertTrue(unknown.exists())
                self.assertTrue(source.exists())
