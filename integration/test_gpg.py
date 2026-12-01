"""Real OpenPGP detached-signature integration with ephemeral test keys."""
from dataclasses import replace
from pathlib import Path
import subprocess
import tempfile
import unittest

from updater.apk import VerificationError
from updater.config import App
from updater.upstream import primary_fingerprints, verify_detached, verify_release


class GpgIntegration(unittest.TestCase):
    def test_detached_valid_tampered_wrong_and_missing_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "gnupg"
            home.mkdir(mode=0o700)

            def gpg(*args):
                return subprocess.run(["gpg", "--homedir", str(home), "--batch", "--no-tty",
                                       *args], check=True, capture_output=True).stdout

            gpg("--pinentry-mode", "loopback", "--passphrase", "",
                "--quick-generate-key", "Fixture <fixture@example.invalid>", "rsa2048", "sign", "1d")
            fingerprint, = primary_fingerprints(gpg("--with-colons", "--fingerprint",
                                                     "--list-keys").decode())
            key = root / "key.asc"
            key.write_bytes(gpg("--armor", "--export", fingerprint))
            apk = root / "fixture.apk"
            apk.write_bytes(b"fixture APK bytes")
            sig = root / "fixture.apk.sig"
            gpg("--pinentry-mode", "loopback", "--passphrase", "", "--digest-algo", "SHA256",
                "--output", str(sig), "--detach-sign", str(apk))
            verify_detached(apk, sig.read_bytes(), key, fingerprint)
            with self.assertRaises(VerificationError):
                verify_detached(apk, sig.read_bytes(), key, "A"*40)
            with self.assertRaises(VerificationError):
                verify_detached(apk, sig.read_bytes(), root / "missing.asc", fingerprint)
            apk.write_bytes(b"tampered bytes")
            with self.assertRaises(VerificationError):
                verify_detached(apk, sig.read_bytes(), key, fingerprint)
            app = App("com.v2ray.ang.fdroid", "example/fixture", ".*", 2, "a"*64)
            with self.assertRaises(VerificationError):
                verify_release(app, None, apk, "", None, root)
            app = replace(app, gpg_fingerprint=fingerprint)
            with self.assertRaises(VerificationError):
                verify_release(app, None, apk, "", None, root)
