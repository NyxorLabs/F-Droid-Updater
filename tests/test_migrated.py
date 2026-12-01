import unittest

from updater.migrated import assert_floor, latest_records, retained
from updater.repository import RepositoryError


class MigratedPolicyTests(unittest.TestCase):
    def test_numeric_retention(self):
        versions = {"a": ("a.apk", "a", 1, 10), "b": ("b.apk", "b", 1, 2),
                    "c": ("c.apk", "c", 1, 9)}
        self.assertEqual(set(retained(versions, 2)), {"a", "c"})
        self.assertEqual(latest_records({"p": versions})["p"], versions["a"])

    def test_floor_rejects_missing_downgrade_and_replacement(self):
        floor = {"p": ["old.apk", "a", 1, 10]}
        for candidate in ({}, {"p": ["old.apk", "a", 1, 9]},
                          {"p": ["new.apk", "b", 1, 10]}):
            with self.assertRaises(RepositoryError):
                assert_floor(candidate, floor)
        assert_floor({"p": ["old.apk", "a", 1, 10]}, floor)
        assert_floor({"p": ["new.apk", "b", 1, 11]}, floor)
