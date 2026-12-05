"""Private staging only: files here are NOT verified Android packages."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import tempfile
import time

from .github import CHUNK, TransferError


def sha256_file(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def stage(root, app, asset, client, *, progress=None):
    # All directories are operator-controlled; no production repo mount is needed.
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    with (root / ".lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        directory = root / app.id / str(asset.id)
        directory.mkdir(parents=True, exist_ok=True)
        target = directory / asset.name
        metadata = directory / "receipt.json"
        identity = {"repository": asset.repository, "tag": asset.tag, "asset_id": asset.id,
                    "name": asset.name, "size": asset.size, "upstream_sha256": asset.digest}
        try:
            if metadata.is_file() and target.is_file() and target.stat().st_size == asset.size:
                previous = json.loads(metadata.read_text(encoding="utf-8"))
                actual = sha256_file(target)
                if (isinstance(previous, dict)
                        and all(previous.get(k) == v for k, v in identity.items())
                        and previous.get("sha256") == actual
                        and (asset.digest is None or asset.digest == actual)):
                    return target, actual, True
        except (OSError, ValueError):
            pass

        def download():
            digest = hashlib.sha256()
            received, last = 0, time.monotonic()
            if progress:
                progress(0, asset.size)
            temp = None
            receipt = None
            try:
                with tempfile.NamedTemporaryFile(dir=directory, prefix=".download-", delete=False) as handle:
                    temp = Path(handle.name)
                    def write(chunk):
                        nonlocal received, last
                        handle.write(chunk)
                        digest.update(chunk)
                        received += len(chunk)
                        now = time.monotonic()
                        if progress and (now - last >= 1 or received == asset.size):
                            progress(received, asset.size)
                            last = now
                    client.transfer(asset, write)
                    handle.flush()
                    os.fsync(handle.fileno())
                actual = digest.hexdigest()
                if temp.stat().st_size != asset.size:
                    raise TransferError("APK size mismatch")
                if asset.digest is not None and actual != asset.digest:
                    raise TransferError("APK SHA-256 mismatch")
                # A crash between replacements is safe: the receipt is checked on reuse.
                with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=directory,
                                                 prefix=".receipt-", delete=False) as handle:
                    receipt = Path(handle.name)
                    json.dump(dict(identity, sha256=actual, apk_signature_verified=False), handle)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(temp, target)
                os.replace(receipt, metadata)
                return target, actual, False
            finally:
                for path in (temp, receipt):
                    if path is not None:
                        path.unlink(missing_ok=True)

        return client.retry(download)
