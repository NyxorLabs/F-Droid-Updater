import importlib.util
from pathlib import Path
import unittest


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).resolve().parents[1] / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


alpine = load("distfiles", "verify-alpine-distfiles.py")
acme = load("crates", "review-acme-crates.py")


class DistfileTests(unittest.TestCase):
    def test_checksum_list(self):
        recipe = 'sha512sums="\n' + 'a'*128 + '  source.tar.gz\n' + 'b'*128 + '  fix.patch\n"\n'
        self.assertEqual(alpine.checksum_entries(recipe), {"source.tar.gz": "a"*128, "fix.patch": "b"*128})
        for bad in ("sha512sums=\"$dynamic\"\n", recipe + recipe, recipe.replace("fix.patch", "../fix.patch")):
            with self.assertRaises(ValueError):
                alpine.checksum_entries(bad)

    def test_pinned_urls(self):
        row = {"origin": "busybox", "commit": "a"*40, "recipe_url":
               "https://raw.githubusercontent.com/alpinelinux/aports/" + "a"*40 + "/main/busybox/APKBUILD"}
        urls = alpine.candidate_urls(row, "fix.patch", "v3.24")
        self.assertTrue(urls[0].endswith("/main/busybox/fix.patch"))
        self.assertEqual(urls[1], "https://distfiles.alpinelinux.org/distfiles/v3.24/fix.patch")
        with self.assertRaises(ValueError):
            alpine.candidate_urls(row, "../private", "v3.24")

    def test_crate_url(self):
        self.assertEqual(acme.crate_url("serde", "1.0.1"), "https://static.crates.io/crates/serde/serde-1.0.1.crate")
        with self.assertRaises(ValueError):
            acme.crate_url("../private", "1.0.1")
