import json
from pathlib import Path
import tempfile
import unittest

from updater.branding import load_branding
from updater.repository import RepositoryError


class BrandingConfigTests(unittest.TestCase):
    def test_strict_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertIsNone(load_branding(root))
            path = root / "branding.json"
            valid = {"name": "Test", "description": "Description", "icon": "repo-icon.png"}
            path.write_text(json.dumps(valid))
            self.assertEqual(load_branding(root), valid)
            for value in (dict(valid, icon="../repo.keystore"),
                          dict(valid, repo_url="https://other.invalid/repo"),
                          dict(valid, name=""), dict(valid, description="x"*1001)):
                path.write_text(json.dumps(value))
                with self.assertRaises(RepositoryError):
                    load_branding(root)
            path.unlink()
            path.symlink_to(root / "missing")
            with self.assertRaises(RepositoryError):
                load_branding(root)
