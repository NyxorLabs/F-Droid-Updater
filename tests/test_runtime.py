import os
import json
import sys
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from updater.runtime import tool_identity_environment, tool_environment, unique_name
from updater.webapp import default_data_root, persistent_mount


class RuntimeTests(unittest.TestCase):
    def test_synthetic_name_does_not_collide(self):
        self.assertEqual(unique_name("u", 123, {"u123", "u123_"}), "u123__")

    def test_sanitized_tool_env(self):
        with patch.dict(os.environ, {"LD_PRELOAD": "libnss_wrapper.so",
                "NSS_WRAPPER_PASSWD": "/tmp/p", "NSS_WRAPPER_GROUP": "/tmp/g",
                "GITHUB_TOKEN": "fixture"}, clear=True):
            self.assertEqual(tool_identity_environment(), {"LD_PRELOAD": "libnss_wrapper.so",
                "NSS_WRAPPER_PASSWD": "/tmp/p", "NSS_WRAPPER_GROUP": "/tmp/g"})
        with patch.dict(os.environ, {"LD_PRELOAD": "other.so"}, clear=True):
            self.assertEqual(tool_identity_environment(), {})

    def test_tool_environment_is_allowlisted(self):
        with patch.dict(os.environ, {
                "LD_PRELOAD": "libnss_wrapper.so",
                "NSS_WRAPPER_PASSWD": "/tmp/p", "NSS_WRAPPER_GROUP": "/tmp/g",
                "PATH": "/untrusted", "JAVA_TOOL_OPTIONS": "fixture",
                "FDROID_ADMIN_PASSWORD": "fixture", "GITHUB_TOKEN": "fixture",
                "FDROID_TEST_PASSWORD": "fixture", "HOME": "/untrusted",
                "TMPDIR": "/untrusted", "PYTHONPATH": "/untrusted"}, clear=True):
            self.assertEqual(tool_environment("/work", temporary="/work/tmp"), {
                "PATH": "/usr/bin:/bin", "HOME": "/work", "TMPDIR": "/work/tmp",
                "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8",
                "LD_PRELOAD": "libnss_wrapper.so",
                "NSS_WRAPPER_PASSWD": "/tmp/p", "NSS_WRAPPER_GROUP": "/tmp/g"})

    def test_repository_command_only_passes_explicit_password(self):
        from updater.repository import command
        with tempfile.TemporaryDirectory() as work, patch.dict(os.environ, {
                "GITHUB_TOKEN": "fixture", "FDROID_ADMIN_PASSWORD": "fixture",
                "FDROID_TEST_PASSWORD": "inherited", "UNRELATED_SECRET": "fixture"}):
            args = [sys.executable, "-I", "-c", "import os,json; print(json.dumps(dict(os.environ)))"]
            plain = json.loads(command(args, work))
            signing = json.loads(command(args, work, password="explicit-fixture"))
            for env in (plain, signing):
                self.assertNotIn("GITHUB_TOKEN", env)
                self.assertNotIn("FDROID_ADMIN_PASSWORD", env)
                self.assertNotIn("UNRELATED_SECRET", env)
            self.assertNotIn("FDROID_TEST_PASSWORD", plain)
            self.assertEqual(signing["FDROID_TEST_PASSWORD"], "explicit-fixture")

    def test_private_fallback_only_for_pristine_unmounted_data(self):
        with tempfile.TemporaryDirectory() as root:
            data, temporary = Path(root) / "data", Path(root) / "tmp"
            (data / "repository").mkdir(parents=True)
            temporary.mkdir()
            mountinfo = "11 1 0:1 / / rw - overlay overlay rw\n"
            from updater.webapp import storage_directory
            def inaccessible(path, **kwargs):
                if Path(path) == data:
                    raise ValueError("not writable")
                return storage_directory(path, **kwargs)
            with patch("updater.webapp.storage_directory", side_effect=inaccessible):
                fallback = default_data_root(data, temporary, mountinfo)
                self.assertEqual(fallback.stat().st_mode & 0o777, 0o700)
                self.assertEqual(default_data_root(data, temporary, mountinfo), fallback)
                for target in (data, data / "repository"):
                    with self.assertRaisesRegex(ValueError, "not writable"):
                        default_data_root(data, temporary, mountinfo + f"12 11 0:2 / {target} rw - zfs pool rw\n")
                (data / "config").mkdir()
                with self.assertRaisesRegex(ValueError, "not writable"):
                    default_data_root(data, temporary, mountinfo)

    def test_nested_tmpfs_is_not_persistent(self):
        info = ("11 1 0:1 / / rw - overlay overlay rw\n"
                "12 11 0:2 / /data rw - zfs pool/data rw\n"
                "13 12 0:3 / /data/repository rw - tmpfs tmpfs rw\n")
        self.assertTrue(persistent_mount("/data/config", info))
        self.assertFalse(persistent_mount("/data/repository", info))
