import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location("full_debian", Path(__file__).resolve().parents[1] / "scripts/verify-debian-source-content.py")
review = importlib.util.module_from_spec(spec)
spec.loader.exec_module(review)


class FullDebianTests(unittest.TestCase):
    def test_signed_dsc(self):
        raw = ("-----BEGIN PGP SIGNED MESSAGE-----\nHash: SHA256\n\n"
               "Format: 3.0 (quilt)\nSource: demo\nVersion: 1:2.0-1\n"
               "Checksums-Sha256:\n " + "a"*64 + " 42 demo_2.0.orig.tar.gz\n"
               "-----BEGIN PGP SIGNATURE-----\nignored\n-----END PGP SIGNATURE-----\n").encode()
        self.assertEqual(review.parse_dsc(raw, "demo", "1:2.0-1"), {"demo_2.0.orig.tar.gz": ("a"*64, 42)})
        with self.assertRaises(ValueError):
            review.parse_dsc(raw, "demo", "2.0-1")

    def test_unsafe_or_duplicate_entry(self):
        for suffix in (" ../file.tar.gz", " file.tar.gz\n " + "b"*64 + " 42 file.tar.gz"):
            raw = ("Source: demo\nVersion: 1\nChecksums-Sha256:\n " + "a"*64 + " 42" + suffix + "\n").encode()
            with self.assertRaises(ValueError):
                review.parse_dsc(raw, "demo", "1")

    def test_alias_and_extra_source(self):
        raw = ("Source: demo\nVersion: 1\nChecksums-Sha1:\n " + "a"*40 +
               " 42 demo_1.orig.tar.gz\nChecksums-Sha256:\n " + "b"*64 +
               " 42 demo_1.orig.tar.gz\n").encode()
        entries, extras = review.match_dsc_files(raw, "demo", "1",
            {"demo_0.orig.tar.gz": "a"*40, "demo_1.git.tar.xz": "c"*40})
        self.assertEqual(entries, [("demo_1.orig.tar.gz", "a"*40, "b"*64, 42, "demo_0.orig.tar.gz")])
        self.assertEqual(extras, [("demo_1.git.tar.xz", "c"*40)])
        with self.assertRaises(ValueError):
            review.match_dsc_files(raw, "demo", "1", {"demo_1.orig.tar.gz": "d"*40})
