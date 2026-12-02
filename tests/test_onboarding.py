from pathlib import Path
import tempfile
import unittest

from PIL import Image

from updater.onboarding import connection_files, connection_state, write_connection
from updater.repository import RepositoryError


class OnboardingTests(unittest.TestCase):
    def test_connection_identity_and_tamper(self):
        data = {"repo_url": "https://example.invalid/fdroid/repo", "fingerprint": "a"*64}
        files = connection_files(data)
        self.assertEqual(files["repo-link.txt"],
                         (data["repo_url"] + "?fingerprint=" + data["fingerprint"] + "\n").encode())
        self.assertEqual(files, connection_files(data))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertFalse(connection_state(root, files))
            write_connection(root, files)
            self.assertTrue(connection_state(root, files))
            with Image.open(root / "add-repo.png") as image:
                self.assertEqual(image.format, "PNG")
                self.assertEqual(image.width, image.height)
                image.verify()
            (root / "repo-link.txt").unlink()
            with self.assertRaises(RepositoryError):
                connection_state(root, files)

    def test_invalid_identity(self):
        with self.assertRaises(RepositoryError):
            connection_files({"repo_url": "http://example.invalid/repo", "fingerprint": "a"*64})
