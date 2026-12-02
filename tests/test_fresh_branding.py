import tempfile
import unittest
from pathlib import Path
from PIL import Image
from updater.fresh import repository_icon
from updater.repository import RepositoryError


class BrandingTests(unittest.TestCase):
    def test_icon(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source, dest = root / "source.png", root / "dest.png"
            repository_icon(dest)
            with Image.open(dest) as image:
                self.assertEqual(image.size, (96, 96))
            Image.new("RGB", (72, 80), "green").save(source)
            repository_icon(dest, source)
            with Image.open(dest) as image:
                self.assertEqual(image.size, (72, 80))
            source.write_bytes(b"not an image")
            with self.assertRaises(RepositoryError):
                repository_icon(dest, source)
            Image.new("RGB", (8, 8), "green").save(source)
            with self.assertRaises(RepositoryError):
                repository_icon(dest, source)
