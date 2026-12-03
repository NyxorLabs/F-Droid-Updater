"""Fresh automatic startup must preserve repository identity and data."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from updater.install import ensure_installed, service_lock
from updater.repository import RepositoryError


class InstallStartupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        base = Path(self.temp.name)
        self.config = base / "apps.yml"
        self.root, self.private, self.public, self.staging, self.state = (
            base / name for name in ("bootstrap", "private", "public", "staging", "state"))
        for path in (self.root, self.private, self.public, self.staging, self.state):
            path.mkdir()
        self.url = "https://fdroid.example.org/fdroid/repo"
        self.args = (self.config, self.root, self.private, self.public,
                     self.staging, self.state, self.url, "Test")

    def initialize_dirs(self):
        for name in ("legacy", "secrets"):
            (self.root / "initialized" / name).mkdir(parents=True, exist_ok=True)

    def test_fresh_start_delegates_to_one_time_install(self):
        with patch("updater.install.fresh_install", return_value={"status": "installed"}) as install:
            self.assertEqual(ensure_installed(*self.args)["status"], "installed")
            install.assert_called_once()

    def test_restart_verifies_without_installing(self):
        self.initialize_dirs()
        with patch("updater.install.load_config", return_value=()), \
                patch("updater.install.check_migrated", return_value={"status": "verified", "repo_url": self.url}) as check, \
                patch("updater.install.fresh_install") as install:
            self.assertEqual(ensure_installed(*self.args)["status"], "verified")
            check.assert_called_once()
            install.assert_not_called()

    def test_missing_identity_with_existing_data_is_not_reset(self):
        (self.private / "published-floor.json").write_text("{}")
        with patch("updater.install.fresh_init") as init:
            with self.assertRaises(RepositoryError):
                ensure_installed(*self.args)
            init.assert_not_called()

    def test_incomplete_initialized_directory_is_not_reset(self):
        (self.root / "initialized").mkdir()
        with patch("updater.install.fresh_install") as install:
            with self.assertRaises(RepositoryError):
                ensure_installed(*self.args)
            install.assert_not_called()

    def test_changed_url_is_rejected(self):
        self.initialize_dirs()
        with patch("updater.install.load_config", return_value=()), \
                patch("updater.install.check_migrated", return_value={"repo_url": "https://old.example.org/repo"}):
            with self.assertRaisesRegex(RepositoryError, "URL differs"):
                ensure_installed(*self.args)

    def test_single_service_lock(self):
        with service_lock(self.root):
            with self.assertRaisesRegex(RepositoryError, "Another updater"):
                with service_lock(self.root):
                    self.fail("Second owner acquired lock")
        with service_lock(self.root):
            pass
