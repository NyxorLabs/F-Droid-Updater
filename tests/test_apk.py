from dataclasses import replace
import hashlib
import json
import os
import sys
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from updater.apk import ApkInfo, VerificationError, inspect_apk, validate_policy, verify_staged, run_tool
from updater.config import load_config
from updater.github import Asset

APP = load_config(Path(__file__).resolve().parents[1] / "apps.example.yml")[1]
SIGNER = "a" * 64
APP = replace(APP, signer_sha256=SIGNER)
INFO = ApkInfo(APP.id, 32, "2.2.0", SIGNER)
DATA = b"fixture apk bytes"
DIGEST = hashlib.sha256(DATA).hexdigest()


def runner(args):
    if args[0] == "apksigner":
        return f"Verifies\nSigner #1 certificate SHA-256 digest: {SIGNER}\n"
    return f"package: name='{APP.id}' versionCode='32' versionName='2.2.0' platformBuildVersionName='16'\n"


class ApkTests(unittest.TestCase):
    def test_parser_process_has_no_inherited_service_secrets(self):
        # A real child process, not merely an assertion on mock kwargs.
        sentinel = {"FDROID_ADMIN_PASSWORD": "fake-admin-secret",
                    "GITHUB_TOKEN": "fake-github-secret",
                    "FDROID_TEST_PASSWORD": "fake-signing-secret",
                    "OTHER_PRIVATE_SETTING": "fake-unrelated-secret",
                    "JAVA_TOOL_OPTIONS": "fake-java-options",
                    "PYTHONPATH": "/not/trusted",
                    "HOME": "/not/private", "TMPDIR": "/not/private"}
        with patch.dict(os.environ, sentinel):
            result = json.loads(run_tool([sys.executable, "-I", "-c",
                "import json,os,sys; print(json.dumps({'env':dict(os.environ),"
                "'cwd':os.getcwd(),'stdin':sys.stdin.read()}))"]))
        for key in sentinel.keys() - {"HOME", "TMPDIR"}:
            self.assertNotIn(key, result["env"])
        self.assertEqual(result["env"]["PATH"], "/usr/bin:/bin")
        self.assertEqual(result["env"]["HOME"], result["cwd"])
        self.assertEqual(result["env"]["TMPDIR"], result["cwd"])
        self.assertTrue(result["cwd"].startswith("/tmp/fdroid-apk-tool-"))
        self.assertFalse(Path(result["cwd"]).exists())
        self.assertEqual(result["stdin"], "")

    def test_parser_timeout_cleans_private_working_directory(self):
        import subprocess
        directories = []
        def timeout(args, **kwargs):
            directories.append(Path(kwargs["cwd"]))
            self.assertTrue(directories[-1].is_dir())
            self.assertTrue(kwargs["close_fds"])
            self.assertEqual(kwargs["stdin"], subprocess.DEVNULL)
            raise subprocess.TimeoutExpired(args, 120)
        with patch("updater.apk.subprocess.run", side_effect=timeout):
            with self.assertRaisesRegex(VerificationError, "timed out"):
                run_tool(["aapt"])
        self.assertEqual(len(directories), 1)
        self.assertFalse(directories[0].exists())

    def test_metadata(self):
        self.assertEqual(inspect_apk("sample.apk", runner), INFO)

    def test_multiple_signers(self):
        def multi(args):
            return runner(args) + f"Signer #2 certificate SHA-256 digest: {SIGNER}\n"
        with self.assertRaises(VerificationError):
            inspect_apk("sample.apk", multi)

    def test_tool_failure(self):
        def fail(args):
            raise VerificationError("bad signature")
        with self.assertRaisesRegex(VerificationError, "bad signature"):
            inspect_apk("sample.apk", fail)

    def test_missing_metadata(self):
        with self.assertRaises(VerificationError):
            inspect_apk("sample.apk", lambda args: runner(args) if args[0] == "apksigner" else "")

    def test_policy_rejects_wrong_package_unpinned_and_wrong_signer(self):
        for app, info in [(APP, replace(INFO, package="other.app")),
                          (replace(APP, signer_sha256=None), INFO),
                          (APP, replace(INFO, signer_sha256="b" * 64))]:
            with self.subTest(app=app, info=info), self.assertRaises(VerificationError):
                validate_policy(app, info, DIGEST)

    def test_policy_rollback_and_same_version_replacement(self):
        previous = dict(package=APP.id, signer_sha256=SIGNER, version_code=32, sha256=DIGEST)
        validate_policy(APP, INFO, DIGEST, previous)
        validate_policy(APP, replace(INFO, version_code=33), "b" * 64, previous)
        for info, digest in [(replace(INFO, version_code=31), DIGEST), (INFO, "b" * 64)]:
            with self.assertRaises(VerificationError):
                validate_policy(APP, info, digest, previous)

    def test_invalid_ledger(self):
        with self.assertRaises(VerificationError):
            validate_policy(APP, INFO, DIGEST, {"version_code": 32})

    def test_persistent_decisions_and_quarantine(self):
        asset = Asset(1, "Lagrange-2.2.0.apk", len(DATA), DIGEST, "", "v2.2.0", APP.repository)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            directory = root / APP.id / "1"
            directory.mkdir(parents=True)
            path = directory / asset.name
            path.write_bytes(DATA)
            self.assertEqual(verify_staged(root, APP, asset, path, DIGEST, runner), INFO)
            ledger = root / APP.id / "accepted.json"
            previous = ledger.read_bytes()
            self.assertEqual(json.loads(previous)["version_code"], 32)
            self.assertEqual(json.loads((directory / "verification.json").read_text())["status"], "accepted")
            with self.assertRaises(VerificationError):
                verify_staged(root, replace(APP, signer_sha256="b" * 64), asset, path, DIGEST, runner)
            self.assertEqual(json.loads((directory / "verification.json").read_text())["status"], "quarantined")
            self.assertEqual(ledger.read_bytes(), previous)
            self.assertEqual(path.read_bytes(), DATA)

    def test_tampering_rejected(self):
        asset = Asset(1, "Lagrange-2.2.0.apk", len(DATA), DIGEST, "", "v2.2.0", APP.repository)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            directory = root / APP.id / "1"
            directory.mkdir(parents=True)
            path = directory / asset.name
            path.write_bytes(b"x" * len(DATA))
            with self.assertRaises(VerificationError):
                verify_staged(root, APP, asset, path, DIGEST, runner)
            self.assertFalse((root / APP.id / "accepted.json").exists())
