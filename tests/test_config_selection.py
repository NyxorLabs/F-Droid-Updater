from pathlib import Path
import tempfile
import unittest

import yaml

from updater.config import ConfigError, load_config
from updater.selection import SelectionError, select_asset


ROOT = Path(__file__).resolve().parents[1]


def release(*names, prerelease=False, draft=False):
    return {"draft": draft, "prerelease": prerelease,
            "assets": [{"name": name} for name in names]}


class ConfigTests(unittest.TestCase):
    def setUp(self):
        self.example = ROOT / "apps.example.yml"
        self.apps = load_config(self.example)

    def test_examples(self):
        self.assertEqual([app.id for app in self.apps],
                         ["com.v2ray.ang.fdroid", "com.vangeaux.lagrange"])

    def test_bad_config(self):
        base = yaml.safe_load(self.example.read_text())
        for field, value in [("id", "../bad"), ("repository", "https://example.com"),
                             ("asset_pattern", "["), ("keep_versions", True),
                             ("keep_versions", 0)]:
            with self.subTest(field=field, value=value), tempfile.TemporaryDirectory() as tmp:
                raw = dict(base["apps"][0], **{field: value})
                path = Path(tmp) / "apps.yml"
                path.write_text(yaml.safe_dump({"apps": [raw]}))
                with self.assertRaises(ConfigError):
                    load_config(path)

    def test_permanent_variant_states_validate_and_default(self):
        from updater.config import parse_config
        raw = dict(yaml.safe_load(self.example.read_text())["apps"][0],
                   extra_patterns=[r"second\.apk", r"third\.apk"])
        legacy, = parse_config({"apps": [raw]})
        self.assertEqual([legacy.variant_state(i) for i in range(3)], ["enabled"]*3)
        active, = parse_config({"apps": [dict(raw, paused_variants=[2], removed_variants=[3])]})
        self.assertEqual([active.variant_state(i) for i in range(3)], ["enabled", "paused", "removed"])
        for bad in ({"paused_variants": [True]}, {"removed_variants": [0]},
                    {"paused_variants": [4]}, {"removed_variants": [2, 2]},
                    {"paused_variants": [2], "removed_variants": [2]},
                    {"removed_variants": "2"}):
            with self.subTest(bad=bad), self.assertRaises(ConfigError):
                parse_config({"apps": [dict(raw, **bad)]})

    def test_duplicate_ids(self):
        raw = yaml.safe_load(self.example.read_text())
        raw["apps"].append(raw["apps"][0])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "apps.yml"
            path.write_text(yaml.safe_dump(raw))
            with self.assertRaises(ConfigError):
                load_config(path)

    def test_v2rayng_selects_fdroid_arm64_only(self):
        names = ["v2rayNG_2.3.15-fdroid_arm64-v8a.apk",
                 "v2rayNG_2.3.15_arm64-v8a.apk",
                 "v2rayNG_2.3.15-fdroid_universal.apk"]
        self.assertEqual(select_asset(self.apps[0], release(*names))["name"], names[0])

    def test_lagrange_universal(self):
        names = ["Lagrange-2.2.0.apk", "Lagrange-2.2.0-arm.apk",
                 "Lagrange-2.2.0-x86.apk", "Lagrange-2.2.0-ru.1.apk"]
        self.assertEqual(select_asset(self.apps[1], release(*names))["name"], names[0])

    def test_selection_rejects_missing_ambiguous_and_unsafe(self):
        for names in [[], ["Lagrange-2.2.0.apk", "Lagrange-2.2.1.apk"],
                      ["../Lagrange-2.2.0.apk"], ["Lagrange-2.2.0.apk.zip"]]:
            with self.subTest(names=names), self.assertRaises(SelectionError):
                select_asset(self.apps[1], release(*names))

    def test_selection_rejects_nonstable(self):
        for state in [{"prerelease": True}, {"draft": True}]:
            with self.subTest(state=state), self.assertRaises(SelectionError):
                select_asset(self.apps[1], release("Lagrange-2.2.0.apk", **state))


if __name__ == "__main__":
    unittest.main()
