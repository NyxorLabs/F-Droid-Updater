"""Verify detached release signatures using independently provisioned public keys."""
import os
from pathlib import Path
import re
import subprocess
import tempfile

from .apk import VerificationError
from .staging import sha256_file
from .runtime import tool_identity_environment

MAX_SIGNATURE = 65536
MAX_KEY = 1024 * 1024
def required(app):
    return app.gpg_fingerprint is not None


def gpg_run(home, *args):
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"),
           "HOME": str(home), "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8",
           **tool_identity_environment()}
    try:
        result = subprocess.run(["gpg", "--no-options", "--homedir", str(home),
                                 "--batch", "--no-tty", "--no-auto-key-retrieve",
                                 *args], env=env, capture_output=True,
                                text=True, errors="replace", timeout=120)
    except (OSError, subprocess.TimeoutExpired):
        raise VerificationError("GPG unavailable or timed out") from None
    if result.returncode:
        raise VerificationError("GPG rejected public key or detached signature")
    return result.stdout


def primary_fingerprints(listing):
    primaries = []
    waiting = False
    for line in listing.splitlines():
        fields = line.split(":")
        if fields[0] == "pub":
            waiting = True
        elif fields[0] == "sub":
            waiting = False
        elif fields[0] == "fpr" and waiting:
            if len(fields) <= 9 or not re.fullmatch(r"[0-9A-F]{40}|[0-9A-F]{64}", fields[9]):
                raise VerificationError("Invalid GPG primary fingerprint")
            primaries.append(fields[9])
            waiting = False
    return primaries


def verify_detached(path, signature, key, fingerprint):
    path, key = Path(path).resolve(), Path(key)
    if (not isinstance(fingerprint, str)
            or not re.fullmatch(r"[0-9A-F]{40}|[0-9A-F]{64}", fingerprint)):
        raise VerificationError("Trusted GPG primary fingerprint required")
    if (not isinstance(signature, bytes) or not 0 < len(signature) <= MAX_SIGNATURE):
        raise VerificationError("Invalid detached signature size")
    if key.is_symlink() or not key.is_file() or not 0 < key.stat().st_size <= MAX_KEY:
        raise VerificationError("Missing or oversized trusted GPG public key")
    with tempfile.TemporaryDirectory(prefix="fdroid-gpg-") as directory:
        home = Path(directory)
        sig = home / "release.sig"
        sig.write_bytes(signature)
        gpg_run(home, "--import", str(key.resolve()))
        listing = gpg_run(home, "--with-colons", "--fingerprint", "--list-keys")
        if primary_fingerprints(listing) != [fingerprint]:
            raise VerificationError("GPG public key does not match trusted primary fingerprint")
        status = gpg_run(home, "--status-fd", "1", "--verify", str(sig), str(path))
        fields = [line.split()[1:] for line in status.splitlines()
                  if line.startswith("[GNUPG:] ")]
        rejected = {"BADSIG", "ERRSIG", "EXPSIG", "EXPKEYSIG", "REVKEYSIG",
                    "KEYEXPIRED", "SIGEXPIRED", "NO_PUBKEY", "NODATA", "FAILURE"}
        if any(f and f[0] in rejected for f in fields):
            raise VerificationError("GPG signature invalid, expired or revoked")
        valid = [f for f in fields if f and f[0] == "VALIDSIG"]
        # VALIDSIG: signing fingerprint, date, timestamp, expiration,
        # version, reserved, public key algo, hash algo, class, primary fingerprint.
        if (len(valid) != 1 or len(valid[0]) < 10
                or (valid[0][10] if len(valid[0]) > 10 else valid[0][1]) != fingerprint
                or valid[0][8] not in {"8", "9", "10", "11"}
                or valid[0][9] != "00"):
            raise VerificationError("GPG signature signer or digest policy mismatch")


def verify_release(app, asset, path, digest, github, keys):
    if not required(app):
        return "android_only"
    if not app.gpg_fingerprint:
        raise VerificationError("Upstream GPG verification required; configure trusted fingerprint")
    key = Path(keys) / (app.id + ".asc")
    if key.is_symlink() or not key.is_file():
        raise VerificationError("Trusted upstream GPG public key is missing")
    signature = github.detached_signature(asset)
    verify_detached(path, signature, key, app.gpg_fingerprint)
    if sha256_file(path) != digest:
        raise VerificationError("APK changed during GPG verification")
    return "verified"
