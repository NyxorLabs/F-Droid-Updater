from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
import tempfile
import threading
import unittest
from unittest.mock import patch, Mock

from updater.config import load_config
from updater.github import TransferError
from updater.scheduler import SchedulerError, cycle_lock, healthy, read_status, run_cycle
from updater.repository import RepositoryError

APP = replace(load_config(Path(__file__).resolve().parents[1] / "apps.example.yml")[1],
              signer_sha256="a" * 64)


class SchedulerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        self.root, self.staging, self.state = base / "test", base / "staging", base / "state"
        self.root.mkdir()
        self.config = base / "apps.yml"
        self.client = Mock()
        self.client.latest.return_value = SimpleNamespace(tag="v2.2.0")
        for name, kwargs in [
            ("load_test", {}),
            ("load_config", {"return_value": [APP]}),
            ("stage", {"return_value": (base / "test.apk", "a" * 64, False)}),
            ("verify_staged", {"return_value": SimpleNamespace(version_code=32)}),
            ("publish_test", {}),
            ("prune_test", {"return_value": [("staged", "old")]}),
        ]:
            patcher = patch("updater.scheduler." + name, **kwargs)
            setattr(self, name, patcher.start())
            self.addCleanup(patcher.stop)
        self.current = self.root / "current"
        self.current.symlink_to("snapshots/snapshot-a/repo")
        self.publish_test.return_value = self.current

    def cycle(self, **kwargs):
        return run_cycle(self.config, self.root, self.staging, self.state,
                         client=self.client, **kwargs)

    def test_success_and_unchanged(self):
        self.assertTrue(self.cycle())
        result = read_status(self.state)
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["publication"], "unchanged")
        self.assertTrue(healthy(result))
        self.assertEqual(self.publish_test.call_args.kwargs, {"skip_unchanged": True})
        self.prune_test.assert_not_called()

    def test_new_publication(self):
        def publish(*args, **kwargs):
            self.current.unlink()
            self.current.symlink_to("snapshots/snapshot-b/repo")
            return self.current
        self.publish_test.side_effect = publish
        self.assertTrue(self.cycle())
        self.assertEqual(read_status(self.state)["publication"], "published")

    def test_failure_blocks_publication_and_cleanup(self):
        self.client.latest.side_effect = TransferError("Network error")
        self.assertFalse(self.cycle(auto_prune=True))
        self.publish_test.assert_not_called()
        self.prune_test.assert_not_called()
        self.assertFalse(healthy(read_status(self.state)))

    def test_all_apps_checked_on_partial_failure(self):
        self.load_config.return_value = [APP, replace(APP, id="other.app")]
        self.client.latest.side_effect = [TransferError("Network error"), SimpleNamespace(tag="v1")]
        self.assertFalse(self.cycle())
        self.assertEqual(self.client.latest.call_count, 2)
        self.publish_test.assert_not_called()

    def test_no_pin_blocks_network(self):
        self.load_config.return_value = [replace(APP, signer_sha256=None)]
        self.assertFalse(self.cycle())
        self.client.latest.assert_not_called()

    def test_missing_test_marker_blocks_network(self):
        self.load_test.side_effect = RepositoryError("not initialized")
        self.assertFalse(self.cycle())
        self.client.latest.assert_not_called()

    def test_cleanup_opt_in_after_publication(self):
        self.assertTrue(self.cycle(auto_prune=True))
        self.prune_test.assert_called_once_with(self.root, self.staging, [APP], apply=True)
        self.assertEqual(read_status(self.state)["removed_directories"], 1)

    def test_cleanup_failure_records_published_state(self):
        self.prune_test.side_effect = RepositoryError("cleanup blocked")
        self.assertFalse(self.cycle(auto_prune=True))
        result = read_status(self.state)
        self.assertEqual(result["publication"], "unchanged")
        self.assertEqual(result["cleanup"], "failed")

    def test_publish_failure_blocks_cleanup(self):
        self.publish_test.side_effect = RepositoryError("index error")
        self.assertFalse(self.cycle(auto_prune=True))
        self.prune_test.assert_not_called()

    def test_stop_before_download(self):
        stop = threading.Event()
        stop.set()
        self.assertFalse(self.cycle(stop=stop))
        self.client.latest.assert_not_called()
        self.assertEqual(read_status(self.state)["status"], "stopped")

    def test_single_cycle_lock(self):
        with cycle_lock(self.state):
            with self.assertRaises(SchedulerError):
                self.cycle()

    def test_paths_and_interval_validation(self):
        with self.assertRaises(SchedulerError):
            run_cycle(self.config, self.root, self.root / "nested", self.state)
        with self.assertRaises(SchedulerError):
            self.cycle(interval=5)

    def test_health_expiration(self):
        state = {"status": "running", "last_success_at": 1000, "interval": 300}
        self.assertTrue(healthy(state, now=1200))
        self.assertFalse(healthy(state, now=3500))
        self.assertFalse(healthy(dict(state, status="failed"), now=1200))
        self.assertFalse(healthy({}, now=1200))
