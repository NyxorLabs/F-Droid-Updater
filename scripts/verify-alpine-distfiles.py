#!/usr/bin/env python3
"""Verify checksum-listed Alpine source inputs without running APKBUILD.

This is a bounded, conservative review. Conditional or dynamic source lists,
missing checksum entries, and files outside the fixed mirror are not certified.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import time
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen

NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.+~:-]*")
COMMIT = re.compile(r"[a-f0-9]{40}")
MAX_FILE = 256 * 1024 * 1024
HOSTS = {"raw.githubusercontent.com", "gitlab.alpinelinux.org", "distfiles.alpinelinux.org"}


def checksum_entries(recipe):
    blocks = re.findall(r'(?m)^sha512sums=(["\x27])([\s\S]*?)\1[ \t]*$', recipe)
    if len(blocks) != 1:
        raise ValueError("No unique literal sha512sums block")
    files = {}
    for line in blocks[0][1].splitlines():
        if not line.strip():
            continue
        match = re.fullmatch(r"([a-fA-F0-9]{128})[ \t]+([A-Za-z0-9][A-Za-z0-9_.+~:-]*)", line.strip())
        if not match:
            raise ValueError("Nonliteral checksum entry")
        digest, name = match.groups()
        if name in files and files[name] != digest.lower():
            raise ValueError("Conflicting checksums")
        files[name] = digest.lower()
    if not files:
        raise ValueError("Empty checksum list")
    return files


def candidate_urls(row, name, release):
    if not NAME.fullmatch(name) or not NAME.fullmatch(row["origin"]) or not COMMIT.fullmatch(row["commit"]):
        raise ValueError("Invalid source identity")
    if not re.fullmatch(r"v3\.\d+", release):
        raise ValueError("Unexpected Alpine release")
    suffix = "/" + row["commit"] + "/"
    path = urlsplit(row["recipe_url"]).path
    section = path.split(suffix, 1)[-1].split("/", 1)[0]
    if section not in ("main", "community", "testing"):
        raise ValueError("Unexpected recipe section")
    local = f"https://raw.githubusercontent.com/alpinelinux/aports/{row['commit']}/{section}/{row['origin']}/{quote(name, safe='')}"
    mirror = f"https://distfiles.alpinelinux.org/distfiles/{release}/{quote(name, safe='')}"
    return [local, mirror]


def digest_file(url, expected, deadline, budget):
    if time.monotonic() >= deadline or budget[0] <= 0:
        raise ValueError("Review budget exhausted")
    req = Request(url, headers={"User-Agent": "NyxorLabs/F-Droid-Updater/license-review"})
    with urlopen(req, timeout=20) as response:
        final = urlsplit(response.geturl())
        if final.scheme != "https" or final.hostname not in HOSTS:
            raise ValueError("Unexpected response origin")
        digest = hashlib.sha512()
        size = 0
        while True:
            if time.monotonic() >= deadline:
                raise ValueError("Time budget exhausted")
            chunk = response.read(1024 * 1024)
            if not chunk:
                break
            size += len(chunk)
            budget[0] -= len(chunk)
            if size > MAX_FILE or budget[0] < 0:
                raise ValueError("Download budget exhausted")
            digest.update(chunk)
    if digest.hexdigest() != expected:
        raise ValueError("SHA512 mismatch")
    return size


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--budget-seconds", type=int, default=1200)
    args = parser.parse_args()
    root = args.evidence
    lookup = root / "alpine-source-lookup.json"
    rows = json.loads(lookup.read_text())["sources"]
    repos = (root / "runtime/alpine-repositories.txt").read_text()
    releases = set(re.findall(r"/alpine/(v3\.\d+)/(?:main|community)(?:\s|/|$)", repos))
    if len(releases) != 1:
        raise ValueError("Cannot identify one Alpine release from audited repositories")
    release = releases.pop()
    deadline = time.monotonic() + args.budget_seconds
    budget = [2 * 1024**3]
    results = []
    for index, row in enumerate(rows, 1):
        entry = {"origin": row["origin"], "version": row["version"], "commit": row["commit"], "files": []}
        if row["status"] != "recipe_version_matches":
            entry["status"] = row["status"]
        else:
            try:
                recipe_path = root / "alpine-recipes" / f"{row['origin']}-{row['commit']}.APKBUILD"
                if not NAME.fullmatch(row["origin"]) or not COMMIT.fullmatch(row["commit"]):
                    raise ValueError("Invalid recipe identity")
                recipe = recipe_path.read_bytes()
                if hashlib.sha256(recipe).hexdigest() != row["recipe_sha256"]:
                    raise ValueError("Recipe checksum mismatch")
                files = checksum_entries(recipe.decode())
                for name, digest in files.items():
                    result = {"name": name, "sha512": digest, "status": "not_verified", "errors": []}
                    for url in candidate_urls(row, name, release):
                        try:
                            result.update(status="sha512_verified", url=url,
                                          bytes=digest_file(url, digest, deadline, budget))
                            break
                        except (OSError, ValueError) as exc:
                            result["errors"].append(str(exc)[:240])
                    entry["files"].append(result)
                entry["status"] = ("checksum_list_verified" if all(
                    x["status"] == "sha512_verified" for x in entry["files"]) else "partial")
            except (OSError, ValueError, KeyError) as exc:
                entry.update(status="manual_review", error=str(exc)[:240])
        results.append(entry)
        print(f"Alpine {index}/{len(rows)} {entry['origin']}: {entry['status']}", flush=True)
    counts = dict(Counter(x["status"] for x in results))
    args.output.write_text(json.dumps({
        "review_status": "incomplete", "lookup_sha256": hashlib.sha256(lookup.read_bytes()).hexdigest(),
        "release": release, "counts": counts, "sources": results,
        "limitations": ["Only literal checksum-listed files were checked; compare against the full source list and all build inputs.",
                        "Full archives were hashed but not retained. The successful URLs require durable availability.",
                        "Nginx packages are reviewed separately. Missing files and notices require manual review.",
                        "This is not a complete corresponding-source offer."]}, indent=2) + "\n")
    print("Alpine source checksum review:", json.dumps(counts, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
