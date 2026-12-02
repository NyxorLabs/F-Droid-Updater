import importlib.util
from pathlib import Path
import unittest
import tarfile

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

    def test_notice_links(self):
        def link(name, target, kind=tarfile.SYMTYPE):
            member = tarfile.TarInfo(name)
            member.type = kind
            member.linkname = target
            return member
        members = {
            "doc/java": link("doc/java", "jre"),
            "doc/jre/copyright": link("doc/jre/copyright", "../../common-licenses/GPL-2"),
            "common-licenses/GPL-2": tarfile.TarInfo("common-licenses/GPL-2"),
            "doc/loop": link("doc/loop", "loop"),
            "doc/bad": link("doc/bad", "../../../outside"),
            "doc/missing": link("doc/missing", "absent"),
            "doc/hard/copyright": link("doc/hard/copyright", "common-licenses/GPL-2", tarfile.LNKTYPE),
        }
        self.assertTrue(inventory.notice_exists(members, "doc/java/copyright"))
        self.assertTrue(inventory.notice_exists(members, "doc/hard/copyright"))
        for path in ("doc/loop/copyright", "doc/bad/copyright", "doc/missing/copyright"):
            self.assertFalse(inventory.notice_exists(members, path))

    def test_bad_inventory(self):
        for raw in ("", "broken\trow\n"):
            with self.assertRaises(ValueError):
                inventory.debian_packages(raw)
        with self.assertRaises(ValueError):
            inventory.alpine_packages("P:nginx\n")


if __name__ == "__main__":
    unittest.main()
