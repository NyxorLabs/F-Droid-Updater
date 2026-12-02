#!/usr/bin/env python3
"""Locate Alpine build recipes at recorded commits, without executing recipes.

A version-matched recipe is evidence, not proof of complete corresponding source.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

BASE = "https://raw.githubusercontent.com/alpinelinux/aports"
MIRROR = "https://gitlab.alpinelinux.org/alpine/aports/-/raw"
HOSTS = {"raw.githubusercontent.com", "gitlab.alpinelinux.org"}
MAX_RECIPE = 256 * 1024
ORIGIN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.+-]*")
COMMIT = re.compile(r"[0-9a-f]{40}")
SECTIONS = ("main", "community", "testing")


def literal(recipe, key):
    # No shell expansion, sourcing or evaluation of remote APKBUILD.
    match = re.search(r"^" + re.escape(key) + r"=(?:\"([A-Za-z0-9_.+~-]+)\"|'([A-Za-z0-9_.+~-]+)'|([A-Za-z0-9_.+~-]+))[ \t]*(?:#.*)?$", recipe, re.M)
    return next((s for s in match.groups() if s is not None), None) if match else None


def recipe_urls(origin, commit):
    if not ORIGIN.fullmatch(origin) or not COMMIT.fullmatch(commit):
        raise ValueError("Invalid origin or commit")
    return [f"{base}/{commit}/{section}/{origin}/APKBUILD"
            for base in (BASE, MIRROR) for section in SECTIONS]


def request_recipe(url):
    time.sleep(0.75)
    req = Request(url, headers={"User-Agent": "NyxorLabs-F-Droid-Updater/license-audit"})
    with urlopen(req, timeout=15) as response:
        final = urlsplit(response.geturl())
        if final.scheme != "https" or final.hostname not in HOSTS:
            raise ValueError("Unexpected recipe origin")
        data = response.read(MAX_RECIPE + 1)
        if len(data) > MAX_RECIPE:
            raise ValueError("Oversized recipe")
        if not re.search(rb"(?m)^pkgname=", data):
            raise ValueError("Response is not an APKBUILD")
        return data


def resolve(candidate, directory):
    entry = dict(candidate)
    origin, commit, version = (entry["origin"], entry["commit"], entry["version"])
    if not COMMIT.fullmatch(commit):
        entry["status"] = "missing_build_commit"
        if origin == "nginx" or origin.startswith("nginx-"):
            entry["manual_candidates"] = ["https://github.com/nginx/pkg-oss",
                                          "https://github.com/nginx/docker-nginx",
                                          "https://nginx.org/download/"]
        return entry
    errors = []
    for url in recipe_urls(origin, commit):
        try:
            raw = request_recipe(url)
        except HTTPError as exc:
            if exc.code == 429:
                raise
            if exc.code != 404:
                errors.append(str(exc)[:240])
            continue
        except (URLError, OSError, ValueError) as exc:
            errors.append(str(exc)[:240])
            continue
        recipe = raw.decode("utf-8")
        name, pkgver, pkgrel = (literal(recipe, key) for key in ("pkgname", "pkgver", "pkgrel"))
        filename = f"{origin}-{commit}.APKBUILD"
        (directory / filename).write_bytes(raw)
        entry.update(recipe_url=url, recipe_file="alpine-recipes/" + filename,
                     recipe_sha256=hashlib.sha256(raw).hexdigest(),
                     recipe_pkgname=name, recipe_pkgver=pkgver, recipe_pkgrel=pkgrel)
        if None in (name, pkgver, pkgrel):
            entry["status"] = "recipe_requires_manual_review"
        elif name == origin and f"{pkgver}-r{pkgrel}" == version:
            entry["status"] = "recipe_version_matches"
        else:
            entry["status"] = "recipe_version_mismatch"
        return entry
    entry["status"] = "lookup_failed" if errors else "recipe_not_found"
    if errors:
        entry["errors"] = errors
    return entry


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inventory", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--budget-seconds", type=int, default=600)
    args = parser.parse_args()
    directory = args.output.parent / "alpine-recipes"
    directory.mkdir(exist_ok=True)
    data = json.loads(args.inventory.read_text())
    rows = [c for c in data["source_candidates"] if c["distribution"] == "alpine"]
    deadline = time.monotonic() + args.budget_seconds
    results = []
    failures, stopped = 0, None
    for candidate in rows:
        if not COMMIT.fullmatch(candidate["commit"]):
            results.append(resolve(candidate, directory))
            continue
        if stopped or time.monotonic() >= deadline:
            results.append(dict(candidate, status="not_checked", reason=stopped or "time_budget"))
            continue
        try:
            result = resolve(candidate, directory)
            results.append(result)
            failures = failures + 1 if result["status"] == "lookup_failed" else 0
            if failures >= 8:
                stopped = "repeated_lookup_failures"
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
        "review_status": "incomplete",
        "inventory_sha256": hashlib.sha256(args.inventory.read_bytes()).hexdigest(),
        "counts": counts, "sources": results,
        "limitations": ["APKBUILD files have not been executed or expanded.",
                        "Upstream source archives, patches, licenses and recipe checksums require further verification.",
                        "NGINX packages without an aports commit require separate provenance review.",
                        "This report is not a corresponding-source offer."]}, indent=2) + "\n")
    print("Alpine recipe lookup:", json.dumps(counts, sort_keys=True))


if __name__ == "__main__":
    main()
