import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location(
    "sources", Path(__file__).resolve().parents[1] / "scripts/check-debian-sources.py")
sources = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sources)


class SourceTests(unittest.TestCase):
    def test_exact_package_version_and_hash(self):
        data = {"package": "example", "version": "1:2-3",
                "result": [{"hash": "a"*40}, {"hash": "a"*40}, {"hash": "b"*40}]}
        self.assertEqual(sources.parse_source(data, "example", "1:2-3"), ["a"*40, "b"*40])
        with self.assertRaises(ValueError):
            sources.parse_source(data, "example", "1:2-4")
        data["result"] = [{"hash": "../x"}]
        with self.assertRaises(ValueError):
            sources.parse_source(data, "example", "1:2-3")
