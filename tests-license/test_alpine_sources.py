import importlib.util
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location(
    "alpine", Path(__file__).resolve().parents[1] / "scripts/check-alpine-sources.py")
alpine = importlib.util.module_from_spec(spec)
spec.loader.exec_module(alpine)


class AlpineTests(unittest.TestCase):
    def test_literal_without_execution(self):
        self.assertEqual(alpine.literal("pkgver='1.2.3'\n", "pkgver"), "1.2.3")
        self.assertIsNone(alpine.literal("pkgver=$(command)\n", "pkgver"))
        self.assertIsNone(alpine.literal("pkgver=$other\n", "pkgver"))

    def test_valid_paths(self):
        urls = alpine.recipe_urls("busybox", "a" * 40)
        self.assertEqual(len(urls), 6)
        self.assertTrue(urls[0].startswith("https://raw.githubusercontent.com/alpinelinux/aports/"))
        self.assertTrue(urls[0].endswith("/main/busybox/APKBUILD"))
        for origin, commit in (("../test", "a"*40), ("x", "main"), ("x/y", "a"*40)):
            with self.assertRaises(ValueError):
                alpine.recipe_urls(origin, commit)

    def test_recipe_status(self):
        candidate = {"origin": "busybox", "commit": "a"*40, "version": "1.2-r3"}
        with TemporaryDirectory() as tmp, patch.object(alpine, "request_recipe",
                return_value=b"pkgname=busybox\npkgver=1.2\npkgrel=3\n"):
            result = alpine.resolve(candidate, Path(tmp))
            self.assertEqual(result["status"], "recipe_version_matches")
            result = alpine.resolve(dict(candidate, version="1.2-r4"), Path(tmp))
            self.assertEqual(result["status"], "recipe_version_mismatch")

    def test_mirror_fallback(self):
        from urllib.error import HTTPError
        candidate = {"origin": "busybox", "commit": "a"*40, "version": "1.2-r3"}
        error = HTTPError("https://example.invalid", 403, "Forbidden", {}, None)
        with TemporaryDirectory() as tmp, patch.object(alpine, "request_recipe",
                side_effect=[error, error, error, b"pkgname=busybox\npkgver=1.2\npkgrel=3\n"]):
            result = alpine.resolve(candidate, Path(tmp))
            self.assertEqual(result["status"], "recipe_version_matches")
            self.assertTrue(result["recipe_url"].startswith(alpine.MIRROR))

    def test_missing_nginx_commit(self):
        result = alpine.resolve({"origin": "nginx", "commit": "", "version": "1.2-r1"}, Path("."))
        self.assertEqual(result["status"], "missing_build_commit")
        self.assertIn("https://github.com/nginx/pkg-oss", result["manual_candidates"])
