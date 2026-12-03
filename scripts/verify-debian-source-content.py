#!/usr/bin/env python3
"""Verify complete Debian source file downloads against Snapshot and .dsc metadata.

The .dsc cleartext is parsed, not cryptographically signature-verified. No source
code is executed. Large inputs are streamed and discarded after verification.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import tarfile
import time
from urllib.error import HTTPError
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen

REV = "71d28f7459d967338d031c47e01bea6c703181a1"
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.+~:-]*")
SHA1 = re.compile(r"[a-f0-9]{40}")
SHA256 = re.compile(r"[a-f0-9]{64}")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def parse_dsc(raw, package, version, *, algorithm='Sha256'):
    lines = raw.decode("utf-8").splitlines()
    if lines and lines[0] == "-----BEGIN PGP SIGNED MESSAGE-----":
        require("" in lines, "Invalid cleartext signature framing")
        lines = lines[lines.index("") + 1:]
        require("-----BEGIN PGP SIGNATURE-----" in lines, "Missing signature block")
        lines = lines[:lines.index("-----BEGIN PGP SIGNATURE-----")]
        lines = [line[2:] if line.startswith("- ") else line for line in lines]
    fields = {}
    key = None
    for line in lines:
        if not line.strip():
            continue
        if line[0].isspace():
            require(key is not None, "Unexpected field continuation")
            fields[key] += "\n" + line.strip()
        else:
            key, sep, value = line.partition(":")
            require(sep and re.fullmatch(r"[A-Za-z0-9-]+", key) and key not in fields,
                    "Invalid or duplicate control field")
            fields[key] = value.strip()
    require(fields.get("Source") == package and fields.get("Version") == version,
            "Source or version mismatch in dsc")
    entries = {}
    pattern = {"Sha256": SHA256, "Sha1": SHA1}[algorithm]
    for line in fields.get("Checksums-" + algorithm, "").splitlines():
        if not line.strip():
            continue
        parts = line.split()
        require(len(parts) == 3, "Invalid checksum record")
        digest, size, name = parts
        require(pattern.fullmatch(digest) and size.isdecimal() and NAME.fullmatch(name)
                and name not in entries and int(size) > 0, "Invalid checksum identity")
        entries[name] = (digest, int(size))
    require(entries, "No source file checksum records")
    return entries


def load_packages(root):
    manifest = json.loads((root / "stable-manifest.json").read_text())
    require(manifest["source_commit"] == REV and manifest["publication_approved"] is False,
            "Unexpected stable candidate")
    old = root / "source-materials-rc.3.4-review.tar.gz"
    require(hashlib.sha256(old.read_bytes()).hexdigest() == manifest["prior_review_bundle_sha256"],
            "Previous source evidence mismatch")
    with tarfile.open(old, "r:gz") as t:
        stream = t.extractfile("source-materials/reports/debian-source-lookup.json")
        rows = json.load(stream)["sources"]
    rows += json.loads((root / "base-layer-review/debian-source-lookup.json").read_text())["sources"]
    rows.sort(key=lambda p: (p["package"], p["version"]))
    require(len(rows) == len({(p["package"], p["version"]) for p in rows}) == 302,
            "Unexpected package coverage")
    require(len({f["sha1"] for p in rows for f in p["files"]}) == 972, "Unexpected file coverage")
    return rows


def download_once(identity, deadline, budget, *, expected_size=None, expected_sha256=None, retain=False, name=None):
    require(SHA1.fullmatch(identity), "Invalid Snapshot file identity")
    require(time.monotonic() < deadline and budget[0] > 0, "Review budget exhausted")
    time.sleep(0.75)
    url = "https://snapshot.debian.org/file/" + identity
    if name:
        require(NAME.fullmatch(name), "Invalid source name")
        url += "/" + quote(name, safe="")
    req = Request(url, headers={"User-Agent": "NyxorLabs/F-Droid-Updater/source-review",
                               "Accept-Encoding": "identity", "Cache-Control": "no-cache"})
    sha1, sha256 = hashlib.sha1(), hashlib.sha256()
    size = 0
    data = bytearray() if retain else None
    limit = 2 * 1024**2 if retain else 2 * 1024**3
    with urlopen(req, timeout=30) as r:
        dest = urlsplit(r.geturl())
        require(dest.scheme == "https" and dest.hostname == "snapshot.debian.org" and r.status == 200,
                "Unexpected source response")
        while True:
            require(time.monotonic() < deadline, "Time budget exhausted")
            chunk = r.read(1024**2)
            if not chunk:
                break
            size += len(chunk)
            budget[0] -= len(chunk)
            require(size <= limit and budget[0] >= 0 and
                    (expected_size is None or size <= expected_size), "Download size/budget exceeded")
            sha1.update(chunk)
            sha256.update(chunk)
            if retain:
                data.extend(chunk)
    require(size > 0 and sha1.hexdigest() == identity,
            f"Snapshot SHA1 mismatch: {identity}, received {sha1.hexdigest()}, bytes={size}")
    require(expected_size is None or size == expected_size, "Source file size mismatch")
    require(expected_sha256 is None or sha256.hexdigest() == expected_sha256, "DSC SHA256 mismatch")
    return {"sha1": identity, "sha256": sha256.hexdigest(), "bytes": size, "url": url}, bytes(data) if retain else None


def download(identity, deadline, budget, *, name=None, **kwargs):
    errors = []
    for attempt in range(3):
        try:
            return download_once(identity, deadline, budget, name=name if attempt != 1 else None, **kwargs)
        except (OSError, ValueError) as exc:
            if isinstance(exc, HTTPError) and exc.code == 429:
                raise
            errors.append(str(exc))
            print(f"Retry {attempt+1}/3 {name or identity}: {exc}", flush=True)
            if time.monotonic() >= deadline or budget[0] <= 0:
                break
            if attempt < 2:
                time.sleep(2 * (attempt + 1))
    raise ValueError("; ".join(errors))


def match_dsc_files(raw, package, version, snapshot):
    expected = parse_dsc(raw, package, version)
    sha1s = parse_dsc(raw, package, version, algorithm="Sha1")
    require(expected.keys() == sha1s.keys(), "DSC SHA1 and SHA256 lists differ")
    by_identity = {digest: name for name, digest in snapshot.items()}
    require(len(by_identity) == len(snapshot), "Duplicate snapshot file identity")
    rows = []
    for name, (digest, size) in sorted(expected.items()):
        identity, other_size = sha1s[name]
        require(size == other_size and identity in by_identity, "DSC identity absent from Snapshot or size mismatch")
        rows.append((name, identity, digest, size, by_identity[identity]))
    require(len({r[1] for r in rows}) == len(rows), "Duplicate DSC file identity")
    extras = [(name, digest) for name, digest in snapshot.items() if digest not in {r[1] for r in rows}]
    return rows, extras


def verify_package(p, out, deadline, budget, cache):
    files = {}
    for f in p["files"]:
        require(isinstance(f["name"], str) and NAME.fullmatch(f["name"]) and SHA1.fullmatch(f["sha1"])
                and f["name"] not in files, "Invalid Snapshot file record")
        files[f["name"]] = f["sha1"]
    dsc, = [name for name in files if name.endswith(".dsc")]
    record, raw = download(files[dsc], deadline, budget, retain=True, name=dsc)
    (out / "dsc" / (files[dsc] + ".dsc")).write_bytes(raw)
    expected, extras = match_dsc_files(raw, p["package"], p["version"], {n:h for n,h in files.items() if n != dsc})
    results = [dict(record, name=dsc, status="dsc_snapshot_sha1_verified")]
    for name, identity, digest, size, snapshot_name in expected:
        if identity in cache:
            record = cache[identity]
            require(record["sha256"] == digest and record["bytes"] == size, "Conflicting DSC metadata")
        else:
            record, _ = download(identity, deadline, budget, expected_size=size, expected_sha256=digest, name=snapshot_name)
            cache[identity] = record
        results.append(dict(record, name=name, snapshot_name=snapshot_name, status="full_sha256_verified"))
    for name, identity in extras:
        record, _ = download(identity, deadline, budget, name=name)
        results.append(dict(record, name=name, status="snapshot_extra_sha1_verified"))
    return results


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("materials", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--shard", type=int, required=True)
    p.add_argument("--shards", type=int, default=4)
    p.add_argument("--budget-seconds", type=int, default=1800)
    args = p.parse_args()
    require(0 <= args.shard < args.shards, "Invalid shard")
    rows = load_packages(args.materials)[args.shard::args.shards]
    out = args.output
    out.mkdir(exist_ok=False)
    (out / "dsc").mkdir()
    deadline, budget, cache = time.monotonic() + args.budget_seconds, [8 * 1024**3], {}
    results, consecutive, stopped = [], 0, None
    for n, pkg in enumerate(rows, 1):
        row = {k: pkg[k] for k in ("package", "version")}
        if stopped or time.monotonic() >= deadline or budget[0] <= 0:
            row.update(status="not_checked", reason=stopped or "budget")
        else:
            try:
                row.update(files=verify_package(pkg, out, deadline, budget, cache),
                           status="complete_file_hashes_verified")
                consecutive = 0
            except (OSError, ValueError, UnicodeError) as exc:
                row.update(status="failed", error=str(exc)[:400])
                consecutive += 1
                if isinstance(exc, HTTPError) and exc.code == 429:
                    stopped = "rate_limited"
                elif consecutive >= 8:
                    stopped = "repeated_failures"
        results.append(row)
        print(f"Shard {args.shard} {n}/{len(rows)} {row['package']} {row['version']}: {row['status']}", flush=True)
    count = sum(r["status"] == "complete_file_hashes_verified" for r in results)
    report = {"source_commit": REV, "stable_manifest_sha256": hashlib.sha256(
        (args.materials / "stable-manifest.json").read_bytes()).hexdigest(),
        "shard": args.shard, "shards": args.shards, "verified_packages": count,
        "package_count": len(rows), "packages": results, "publication_approved": False,
        "limitations": ["DSC cleartext signatures were not authenticated.",
                        "Archive payloads were streamed and discarded after verification.",
                        "Full file hash verification is not proof of complete build provenance or notices."]}
    (out / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(f"Debian full verification: {count}/{len(rows)}", flush=True)


if __name__ == "__main__":
    main()
