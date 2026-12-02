import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location(
    "nginx_review", Path(__file__).resolve().parents[1] / "scripts/review-nginx-sources.py")
review = importlib.util.module_from_spec(spec)
spec.loader.exec_module(review)


class NginxReviewTests(unittest.TestCase):
    def test_exact_inventory(self):
        rows = [{"package": k, "version": v} for k, v in review.EXPECTED.items()]
        self.assertTrue(review.versions_match({"alpine_packages": rows}))
        rows[0]["version"] = "1.30.9-r0"
        self.assertFalse(review.versions_match({"alpine_packages": rows}))

    def test_checksums(self):
        text = "a"*128 + "  test.tar.gz\n" + "b"*128 + "  other.tar.gz\n"
        self.assertEqual(review.checksum(text, "test.tar.gz"), "a"*128)
        with self.assertRaises(ValueError):
            review.checksum(text, "missing.tar.gz")
        with self.assertRaises(ValueError):
            review.checksum(text + "c"*128 + "  test.tar.gz\n", "test.tar.gz")
