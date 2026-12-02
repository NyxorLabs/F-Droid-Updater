import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location(
    "inventory", Path(__file__).resolve().parents[1] / "scripts/license-inventory.py")
inventory = importlib.util.module_from_spec(spec)
spec.loader.exec_module(inventory)


class InventoryTests(unittest.TestCase):
    def test_exact_debian_source(self):
        packages = inventory.debian_packages("binary\t1:2+b1\tsource\t1:2\tamd64\t42\n")
        rows = inventory.source_candidates(packages + packages, [])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["version"], "1:2")
        self.assertTrue(rows[0]["lookup"].endswith("/source/1%3A2/srcfiles"))
        self.assertEqual(rows[0]["status"], "unverified")

    def test_alpine_missing_commit(self):
        packages = inventory.alpine_packages(
            "P:nginx\nV:1.0-r1\no:nginx\nL:BSD-2-Clause\nA:x86_64\n\n"
            "P:busybox\nV:1.2-r0\no:busybox\nL:GPL-2.0-only\nc:" + "a"*40 + "\n")
        rows = inventory.source_candidates([], packages)
        self.assertEqual(rows[0]["status"], "unverified")
        self.assertEqual(rows[1]["status"], "missing_build_commit")
        self.assertIsNone(rows[1]["lookup"])

    def test_bad_inventory(self):
        for raw in ("", "broken\trow\n"):
            with self.assertRaises(ValueError):
                inventory.debian_packages(raw)
        with self.assertRaises(ValueError):
            inventory.alpine_packages("P:nginx\n")


if __name__ == "__main__":
    unittest.main()
