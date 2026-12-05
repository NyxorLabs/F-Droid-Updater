import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from updater.runtime import tool_identity_environment, unique_name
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
