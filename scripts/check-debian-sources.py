#!/usr/bin/env python3
"""Locate exact source files and probe availability, without fetching full tarballs.

Snapshot metadata and a successful HTTP response are not a completed source
offer, a signature verification, or proof of a byte-for-byte source match.
"""
import argparse
import json
from pathlib import Path
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen

BASE = "https://snapshot.debian.org"
MAX_METADATA = 2 * 1024 * 1024
USER_AGENT = "NyxorLabs-F-Droid-Updater/license-audit (https://github.com/NyxorLabs/F-Droid-Updater)"


def request(url, *, metadata=False):
    # A serial rate-limited lookup, never request caller-supplied URLs.
    time.sleep(0.75)
    headers = {"User-Agent": USER_AGENT}
    if not metadata:
        headers["Range"] = "bytes=0-0"
    with urlopen(Request(url, headers=headers), timeout=15) as response:
        final = urlsplit(response.geturl())
        if final.scheme != "https" or final.hostname != "snapshot.debian.org":
            raise ValueError("Unexpected response origin")
        if metadata:
            raw = response.read(MAX_METADATA + 1)
            if len(raw) > MAX_METADATA:
                raise ValueError("Oversized metadata")
            return json.loads(raw)
        if response.status not in (200, 206):
            raise ValueError("Unexpected HTTP status")
        if not response.read(1):
            raise ValueError("Empty file response")
        return response.status


def parse_source(data, package, version):
    if data.get("package") != package or data.get("version") != version:
        raise ValueError("Snapshot package/version mismatch")
    rows = data.get("result")
    if not isinstance(rows, list) or not rows or len(rows) > 100:
        raise ValueError("Missing or excessive source file list")
    result = []
    for row in rows:
        digest = row.get("hash")
        if not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{40}", digest):
            raise ValueError("Invalid source file hash")
        result.append(digest)
    return sorted(set(result))


def resolve(candidate, probe):
    package, version = candidate["package"], candidate["version"]
    entry = dict(candidate)
    url = BASE + "/mr/package/{}/{}/srcfiles?fileinfo=1".format(
        quote(package, safe=""), quote(version, safe=""))
    data = request(url, metadata=True)
    hashes = parse_source(data, package, version)
    files = []
    info = data.get("fileinfo") or {}
    for digest in hashes:
        records = info.get(digest) or []
        names = sorted({r["name"] for r in records
                        if isinstance(r, dict) and isinstance(r.get("name"), str)
                        and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.+~:-]*", r["name"])})
        name = names[0] if names else None
        file_url = BASE + "/file/" + digest
        if name:
            file_url += "/" + quote(name, safe="")
        record = {"sha1": digest, "name": name, "url": file_url,
                  "status": "listed_not_probed"}
        if probe:
            try:
                record["http_status"] = request(file_url)
                record["status"] = "range_reachable"
            except (HTTPError, URLError, OSError, ValueError) as exc:
                record["status"] = "probe_failed"
                record["error"] = str(exc)[:240]
                if isinstance(exc, HTTPError) and exc.code == 429:
                    raise
        files.append(record)
    entry["files"] = files
    entry["status"] = ("range_reachable" if probe and
                       all(f["status"] == "range_reachable" for f in files)
                       else "partial_probe" if probe else "metadata_listed")
    return entry


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inventory", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--probe-principal", action="store_true")
    parser.add_argument("--budget-seconds", type=int, default=900)
    args = parser.parse_args()
    data = json.loads(args.inventory.read_text())
    rows = [c for c in data["source_candidates"] if c["distribution"] == "debian"]
    principal = {"fdroidserver", "androguard", "pillow", "pyyaml", "python-qrcode",
                 "apksig", "gnupg2", "openjdk-21", "libxml2"}
    rows.sort(key=lambda c: (c["package"] not in principal, c["package"], c["version"]))
    deadline = time.monotonic() + args.budget_seconds
    results = []
    failures = 0
    stopped = None
    for candidate in rows:
        if stopped or time.monotonic() >= deadline:
            results.append(dict(candidate, status="not_checked", reason=stopped or "time_budget"))
            continue
        try:
            result = resolve(candidate, args.probe_principal and candidate["package"] in principal)
            results.append(result)
            failures = 0
        except (HTTPError, URLError, OSError, ValueError, KeyError, TypeError) as exc:
            results.append(dict(candidate, status="lookup_failed", error=str(exc)[:240]))
            failures += 1
            if isinstance(exc, HTTPError) and exc.code == 429:
                stopped = "rate_limited"
            elif failures >= 8:
                stopped = "repeated_lookup_failures"
    counts = {}
    for entry in results:
        status = entry["status"]
        counts[status] = counts.get(status, 0) + 1
    args.output.write_text(json.dumps({
        "review_status": "incomplete", "inventory_sha256": __import__("hashlib").sha256(args.inventory.read_bytes()).hexdigest(),
        "counts": counts, "sources": results,
        "limitations": ["Range probes check availability only; complete downloads and verification are pending.",
                        "Alpine sources are not checked by this tool.",
                        "The report is not a declaration of license compliance."]}, indent=2) + "\n")
    print("Debian source lookup:", json.dumps(counts, sort_keys=True))
    print("Source review remains incomplete.")


if __name__ == "__main__":
    main()
