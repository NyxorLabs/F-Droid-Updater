#!/usr/bin/env python3
"""Verify registry crate downloads listed in the checksum-verified ACME Cargo.lock.

Never build, execute, extract or source upstream code. Git/path dependencies
require separate review; Cargo.lock alone is not a complete license manifest.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import tarfile
import time
import tomllib
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


def lockfile(path):
    with tarfile.open(path, "r:gz") as archive:
        members = [m for m in archive.getmembers() if m.isfile()
                   and len(Path(m.name).parts) == 2 and Path(m.name).name == "Cargo.lock"]
        if len(members) != 1 or members[0].size > 4 * 1024 * 1024:
            raise ValueError("Expected one bounded root Cargo.lock")
        return archive.extractfile(members[0]).read()


def crate_url(name, version):
    if not re.fullmatch(r"[A-Za-z0-9_-]+", name) or not re.fullmatch(r"[A-Za-z0-9.+_-]+", version):
        raise ValueError("Invalid crate identity")
    return f"https://static.crates.io/crates/{name}/{name}-{version}.crate"


def verify(url, checksum, deadline):
    if time.monotonic() >= deadline:
        raise ValueError("Review time budget exhausted")
    request = Request(url, headers={"User-Agent": "NyxorLabs/F-Droid-Updater/license-review"})
    with urlopen(request, timeout=20) as response:
        dest = urlsplit(response.geturl())
        if dest.scheme != "https" or dest.hostname != "static.crates.io":
            raise ValueError("Unexpected crate origin")
        digest = hashlib.sha256()
        size = 0
        while True:
            if time.monotonic() >= deadline:
                raise ValueError("Review time budget exhausted")
            chunk = response.read(1024 * 1024)
            if not chunk:
                break
            size += len(chunk)
            if size > 128 * 1024**2:
                raise ValueError("Crate exceeds size limit")
            digest.update(chunk)
    if digest.hexdigest() != checksum:
        raise ValueError("SHA256 mismatch")
    return size


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("archive", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--budget-seconds", type=int, default=900)
    args = p.parse_args()
    raw = lockfile(args.archive)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    (args.output.parent / "Cargo.lock").write_bytes(raw)
    packages = tomllib.loads(raw.decode())["package"]
    deadline = time.monotonic() + args.budget_seconds
    rows = []
    for i, pkg in enumerate(packages, 1):
        entry = {k: pkg.get(k) for k in ("name", "version", "source", "checksum")}
        entry["status"] = "local_or_workspace" if not entry["source"] else "manual_review"
        if entry["source"] == "registry+https://github.com/rust-lang/crates.io-index":
            try:
                if not re.fullmatch(r"[a-f0-9]{64}", entry["checksum"] or ""):
                    raise ValueError("Missing or invalid checksum")
                entry["url"] = crate_url(entry["name"], entry["version"])
                entry["bytes"] = verify(entry["url"], entry["checksum"], deadline)
                entry["status"] = "sha256_verified"
            except (OSError, ValueError) as exc:
                entry.update(status="not_verified", error=str(exc)[:240])
        rows.append(entry)
        if i % 10 == 0 or i == len(packages):
            print(f"ACME crates: {i}/{len(packages)} checked", flush=True)
    counts = dict(Counter(x["status"] for x in rows))
    args.output.write_text(json.dumps({
        "review_status": "incomplete", "lock_sha256": hashlib.sha256(raw).hexdigest(),
        "counts": counts, "packages": rows,
        "limitations": ["Registry source archives were checked against Cargo.lock but not retained.",
                        "Git/path dependencies and crate licenses/notices require separate review.",
                        "The generated vendor tree and actual build provenance remain unverified."]}, indent=2) + "\n")
    print("ACME crate review:", json.dumps(counts, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
