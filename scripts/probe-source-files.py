#!/usr/bin/env python3
"""Probe the exact Debian file identities from a prior audit, without rebuilding."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from urllib.parse import urlsplit


def probe(digest):
    if not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{40}", digest):
        raise ValueError("Invalid snapshot file hash")
    time.sleep(0.75)
    url = "https://snapshot.debian.org/file/" + digest
    req = Request(url, headers={"Range": "bytes=0-0", "User-Agent": "NyxorLabs/license-review"})
    with urlopen(req, timeout=15) as response:
        final = urlsplit(response.geturl())
        if final.scheme != "https" or final.hostname != "snapshot.debian.org":
            raise ValueError("Unexpected final source host")
        if response.status not in (200, 206) or not response.read(1):
            raise ValueError("Empty or invalid response")
        return response.status


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("lookup", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--budget-seconds", type=int, default=1800)
    args = p.parse_args()
    raw = args.lookup.read_bytes()
    source = json.loads(raw)
    results, consecutive, stopped = {}, 0, None
    total = len({f['sha1'] for p in source['sources'] for f in p.get('files', [])})
    deadline = time.monotonic() + args.budget_seconds
    for package in source["sources"]:
        for f in package.get("files", []):
            digest = f["sha1"]
            if digest in results:
                continue
            row = {"sha1": digest, "name": f.get("name"),
                   "url": "https://snapshot.debian.org/file/" + digest}
            if stopped or time.monotonic() >= deadline:
                row.update(status="not_checked", reason=stopped or "time_budget")
            else:
                try:
                    row.update(status="range_reachable", http_status=probe(digest))
                    consecutive = 0
                except (OSError, ValueError) as exc:
                    row.update(status="probe_failed", error=str(exc)[:240])
                    consecutive += 1
                    if isinstance(exc, HTTPError) and exc.code == 429:
                        stopped = "rate_limited"
                    elif consecutive >= 8:
                        stopped = "repeated_lookup_failures"
            results[digest] = row
            if len(results) % 25 == 0 or len(results) == total:
                print(f'Debian source files: {len(results)}/{total}; reachable: {sum(r["status"] == "range_reachable" for r in results.values())}', flush=True)
    counts = dict(Counter(x["status"] for x in results.values()))
    args.output.write_text(json.dumps({
        "review_status": "incomplete", "lookup_sha256": hashlib.sha256(raw).hexdigest(),
        "counts": counts, "files": list(results.values()),
        "limitations": ["HTTP range access is not a full download or cryptographic verification.",
                        "Source identity, build completeness and ongoing availability require review.",
                        "This report does not authorize distribution."]}, indent=2) + "\n")
    print("Debian file probes:", json.dumps(counts, sort_keys=True))


if __name__ == "__main__":
    main()
