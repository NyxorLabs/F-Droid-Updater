"""Regression coverage for AUD-02: release transitions and reviewed filters."""
import re
import unittest
from dataclasses import replace

from updater.apk import ApkInfo
from updater.config import App, ConfigError
from updater.discover import filename_rule, review_patterns, check_existing_filters
from updater.github import Asset
from updater.selection import select_asset, SelectionError


def asset(name, tag, number=1):
    return Asset(number, name, 1024, None, "", tag, "example/sample")


def info(version):
    return ApkInfo("org.example.sample", 1, version, "a"*64)


class DiscoveryFilterTests(unittest.TestCase):
    def rule(self, version, name, other=()):
        tag = "v" + version
        item = asset(name, tag)
        return filename_rule(item, info(version), [item] + [
            asset(value, tag, index) for index, value in enumerate(other, 2)])

    def test_audit_beta_regression_and_channel_transitions(self):
        pattern = self.rule("1.2.3-beta.1", "sample-1.2.3-beta.1-arm64.apk",
                            ["sample-1.2.3-beta.1-x86.apk"])
        for version in ("1.2.3-beta.2", "1.2.3-rc.1", "1.2.3",
                        "1.3.0-alpha.16.1", "1.3.0-beta2", "1.3.0-nightly.20261206"):
            name = f"sample-{version}-arm64.apk"
            self.assertIsNotNone(re.fullmatch(pattern, name), version)
            self.assertIsNone(re.fullmatch(pattern, f"sample-{version}-x86.apk"))
            app = App("org.example.sample", "example/sample", pattern, 3,
                      "a"*64, release_channel="all")
            result = select_asset(app, {"draft": False, "prerelease": "-" in version,
                "assets": [{"name": name}, {"name": f"sample-{version}-x86.apk"}]})
            self.assertEqual(result["name"], name)

    def test_stable_and_prefixed_numeric_tokens(self):
        pattern = self.rule("2.1.0", "sample-v2.1.0-universal.apk")
        self.assertIsNotNone(re.fullmatch(pattern, "sample-v2.2.0-rc.1-universal.apk"))
        self.assertIsNone(re.fullmatch(pattern, "sample-v2.2.0-rc.1-arm64.apk"))
        pattern = self.rule("2026.12.05", "sample-2026.12.05.apk")
        self.assertIsNotNone(re.fullmatch(pattern, "sample-2026.12.06.apk"))

    def test_issue_build_keeps_issue_number_and_abi(self):
        pattern = self.rule("2.2.1-issue-444-test.1", "sample-2.2.1-issue-444-test.1-arm64.apk")
        self.assertIsNotNone(re.fullmatch(pattern, "sample-2.2.1-issue-444-test.2-arm64.apk"))
        self.assertIsNone(re.fullmatch(pattern, "sample-2.2.1-issue-445-test.2-arm64.apk"))
        self.assertIsNone(re.fullmatch(pattern, "sample-2.2.1-issue-444-test.2-x86.apk"))

    def test_unknown_and_ambiguous_names_stay_literal(self):
        name = "sample-1.2.3-customhash-arm64.apk"
        self.assertEqual(self.rule("1.2.3-customhash", name), re.escape(name))
        name = "sample-1.2.3-beta.1-arm64.apk"
        self.assertEqual(self.rule("1.2.3-beta.1", name,
                                   ["sample-1.2.3-beta.2-arm64.apk"]), re.escape(name))
        name = "sample-1.2.3-1.2.3.apk"
        self.assertEqual(self.rule("1.2.3", name), re.escape(name))

    def test_review_binds_all_variants_to_verified_names(self):
        app = App("org.example.sample", "example/sample", r"a\.apk", 3, "a"*64,
                  extra_patterns=(r"b\.apk",))
        evidence = (("a.apk", "v1", info("1"), "b"*64),
                    ("b.apk", "v1", info("1"), "c"*64))
        names = ("a.apk", "b.apk", "other.apk")
        for invalid in ([], ["a"], [r".*\.apk", r"b\.apk"],
                        [r"other\.apk", r"b\.apk"], [r"b\.apk", r"a\.apk"], ["[", "b"]):
            with self.subTest(invalid=invalid), self.assertRaises(ConfigError):
                review_patterns((app,), evidence, names, invalid)
        result, = review_patterns((app,), evidence, names, [r"a[.]apk", r"b[.]apk"])
        self.assertEqual(result, replace(app, asset_pattern=r"a[.]apk", extra_patterns=(r"b[.]apk",)))
        with self.assertRaises(ConfigError):
            check_existing_filters((app,), (result,), names)
        check_existing_filters((app,), (app,), names)

    def test_future_ambiguity_fails_closed(self):
        pattern = self.rule("1.2.3-beta.1", "sample-1.2.3-beta.1-arm64.apk")
        app = App("org.example.sample", "example/sample", pattern, 3,
                  "a"*64, release_channel="prerelease")
        with self.assertRaises(SelectionError):
            select_asset(app, {"draft": False, "prerelease": True, "assets": [
                {"name": "sample-1.2.3-beta.2-arm64.apk"},
                {"name": "sample-1.2.3-beta.3-arm64.apk"}]})


    def test_resource_limited_filter_is_rejected_without_hanging(self):
        from time import monotonic
        from updater.filter_match import matching_indices, FilterError
        pattern = r"(a+)+b\.apk"
        name = "a"*80 + ".apk"
        start = monotonic()
        with self.assertRaisesRegex(FilterError, "time limit|resource limits"):
            matching_indices(pattern, [name])
        self.assertLess(monotonic() - start, 8)
        self.assertEqual(matching_indices(r"normal\.apk", ["normal.apk", name]), [0])

    def test_selection_and_review_translate_worker_failure(self):
        from unittest.mock import patch
        from updater.filter_match import FilterError
        app = App("org.example.sample", "example/sample", r"a\.apk", 3, "a"*64)
        evidence = (("a.apk", "v1", info("1"), "b"*64),)
        failure = FilterError("APK filename filter exceeded matching time limit")
        with patch("updater.selection.matching_indices", side_effect=failure):
            with self.assertRaisesRegex(SelectionError, "time limit"):
                select_asset(app, {"draft": False, "prerelease": False, "assets": [{"name": "a.apk"}]})
        with patch("updater.discover.matching_indices", side_effect=failure):
            with self.assertRaisesRegex(ConfigError, "time limit"):
                review_patterns((app,), evidence, ("a.apk",), [r"a\.apk"])
            with self.assertRaisesRegex(ConfigError, "time limit"):
                check_existing_filters((app,), (replace(app, asset_pattern=r"a[.]apk"),), ("a.apk",))

    def test_matching_worker_preserves_python_regex_and_bounds_input(self):
        from updater.filter_match import matching_indices, FilterError
        self.assertEqual(matching_indices(r"(ab)\1\.apk", ["abab.apk", "abcd.apk"]), [0])
        self.assertEqual(matching_indices(r"(?i:apk)\.apk", ["APK.apk", "bad.apk"]), [0])
        for names in (["x"]*1001, ["a"*1025]):
            with self.assertRaisesRegex(FilterError, "input exceeds limits"):
                matching_indices(".*", names)
