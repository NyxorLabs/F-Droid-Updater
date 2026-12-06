"""Verify Android packages without modifying their original signatures."""
from dataclasses import dataclass, asdict
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

from .staging import sha256_file
from .runtime import tool_environment


class VerificationError(RuntimeError):
    """An APK cannot be accepted by the configured policy."""


@dataclass(frozen=True)
class ApkInfo:
    package: str
    version_code: int
    version_name: str
    signer_sha256: str


def run_tool(args):
    try:
        # The APK path is absolute. Do not start a parser in the service's
        # working directory or expose its secrets through inherited env/fds.
        with tempfile.TemporaryDirectory(prefix="fdroid-apk-tool-", dir="/tmp") as work:
            result = subprocess.run(args, cwd=work, env=tool_environment(work, temporary=work),
                                    stdin=subprocess.DEVNULL, close_fds=True,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                    text=True, errors="replace", timeout=120, check=False)
    except (OSError, subprocess.TimeoutExpired):
        raise VerificationError(f"{args[0]} unavailable or timed out") from None
    if result.returncode:
        raise VerificationError(f"{args[0]} rejected APK (exit {result.returncode})")
    return result.stdout


def inspect_apk(path, runner=run_tool):
    path = str(Path(path).resolve())
    output = runner(["apksigner", "verify", "--verbose", "--print-certs", path])
    signers = re.findall(r"^Signer #(\d+) certificate SHA-256 digest:\s*([0-9a-fA-F]{64})\s*$",
                         output, re.MULTILINE)
    # Multiple signers and rotation need an explicit policy; never accept implicitly.
    if len(signers) != 1 or signers[0][0] != "1":
        raise VerificationError("Expected exactly one APK signer")
    badging = runner(["aapt", "dump", "badging", path])
    package_lines = [line for line in badging.splitlines() if line.startswith("package: ")]
    if len(package_lines) != 1:
        raise VerificationError("Missing or ambiguous package metadata")
    line = package_lines[0]
    def field(name):
        matches = re.findall(r"(?:^|\s)" + name + r"='([^']*)'", line)
        if len(matches) != 1:
            raise VerificationError(f"Missing or ambiguous {name}")
        return matches[0]
    package, code, name = field("name"), field("versionCode"), field("versionName")
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+", package):
        raise VerificationError("Invalid Android package name")
    if not re.fullmatch(r"[0-9]{1,10}", code) or not 1 <= int(code) <= 2100000000:
        raise VerificationError("Unsupported Android versionCode")
    # Do not silently ignore the upper 32 bits of versionCode.
    if re.search(r"\bversionCodeMajor=", line):
        major = field("versionCodeMajor")
        if major != "0":
            raise VerificationError("versionCodeMajor is not supported")
    if not name or len(name) > 256:
        raise VerificationError("Invalid Android versionName")
    return ApkInfo(package, int(code), name, signers[0][1].lower())


def atomic_json(path, payload):
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         prefix=".policy-", delete=False) as handle:
            tmp = Path(handle.name)
            json.dump(payload, handle, sort_keys=True)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
        fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def validate_policy(app, info, digest, previous=None):
    if info.package != app.id:
        raise VerificationError("Android application ID mismatch")
    if not app.signer_sha256:
        raise VerificationError("No trusted signer configured; inspect and verify fingerprint independently")
    if info.signer_sha256 != app.signer_sha256:
        raise VerificationError("APK signer does not match trusted certificate")
    if previous is not None:
        if (not isinstance(previous, dict)
                or previous.get("package") != app.id
                or previous.get("signer_sha256") != app.signer_sha256
                or type(previous.get("version_code")) is not int
                or not isinstance(previous.get("sha256"), str)
                or not re.fullmatch(r"[0-9a-f]{64}", previous["sha256"])):
            raise VerificationError("Invalid or incompatible verification ledger")
        if info.version_code < previous["version_code"]:
            raise VerificationError("APK downgrade rejected")
        if info.version_code == previous["version_code"] and digest != previous["sha256"]:
            raise VerificationError("Different APK with previously accepted versionCode")


def verify_staged(root, app, asset, path, expected_digest, runner=run_tool):
    """Record a policy decision. Staging is never a published repository."""
    root = Path(root)
    path = Path(path)
    directory = root / app.id / str(asset.id)
    if path != directory / asset.name:
        raise VerificationError("Unexpected staging path")
    with (root / ".lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        ledger = root / app.id / "accepted.json"
        decision = directory / "verification.json"
        try:
            if path.is_symlink() or not path.is_file() or path.stat().st_size != asset.size:
                raise VerificationError("Staged APK missing or changed")
            digest = sha256_file(path)
            if digest != expected_digest or (asset.digest and digest != asset.digest):
                raise VerificationError("Staged APK SHA-256 changed")
            info = inspect_apk(path, runner)
            if sha256_file(path) != digest:
                raise VerificationError("APK changed during verification")
            try:
                previous = json.loads(ledger.read_text(encoding="utf-8")) if ledger.exists() else None
            except (OSError, ValueError):
                raise VerificationError("Cannot read verification ledger") from None
            validate_policy(app, info, digest, previous)
            payload = dict(asdict(info), sha256=digest, repository=asset.repository,
                           asset_id=asset.id, tag=asset.tag)
            atomic_json(ledger, payload)
            atomic_json(decision, dict(payload, status="accepted"))
            return info
        except VerificationError as exc:
            # Logical quarantine: the original stays in private staging, explicitly rejected.
            # No rejected file or receipt is copied into a public repo.
            atomic_json(decision, {"status": "quarantined", "reason": str(exc),
                                   "asset_id": asset.id})
            raise
