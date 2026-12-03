#!/usr/bin/env python3
"""Identify base-layer source versions absent from the audited final rootfs."""
import hashlib
import importlib.util
import json
from pathlib import Path
import sys


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(file))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


inventory = load("inventory", "license-inventory.py")
debian = load("debian", "check-debian-sources.py")


def main(root, out):
    raw = (root / "runtime/inventory.json").read_bytes()
    inv = json.loads(raw)
    comparison = json.loads((root / "comparison.json").read_text())
    assert comparison["matches_reviewed_package_and_notice_evidence"] and not comparison["publication_approved"]
    old_deb = []
    for line in (root / "debian-base-packages.tsv").read_text().splitlines():
        p, v, s, sv, arch = line.split("\t")
        old_deb.append(dict(package=p, version=v, source=s, source_version=sv, architecture=arch))
    old_alp = inventory.alpine_packages((root / "alpine-base-installed.txt").read_text())
    candidates = inventory.source_candidates(old_deb, old_alp)
    def key(c):
        return (c["distribution"], c["package"], c["version"]) if c["distribution"] == "debian" else (
            c["distribution"], c["origin"], c["version"], c["commit"])
    known = {key(c) for c in inv["source_candidates"]}
    delta = [c for c in candidates if key(c) not in known]
    out.mkdir(exist_ok=False)
    (out / "runtime").mkdir()
    (out / "runtime/alpine-repositories.txt").write_bytes((root / "runtime/alpine-repositories.txt").read_bytes())
    (out / "inventory.json").write_text(json.dumps({
        "review_status": "incomplete", "stable_inventory_sha256": hashlib.sha256(raw).hexdigest(),
        "source_candidates": delta,
        "base_debian_binary_packages": len(old_deb), "base_alpine_binary_packages": len(old_alp),
        "limitations": ["Installed-package records cannot establish coverage of every historical base-image layer.",
                        "Full base build provenance and original license notices require review."]}, indent=2) + "\n")
    rows = []
    for c in delta:
        if c["distribution"] != "debian":
            continue
        try:
            row = debian.resolve(c, True)
        except (OSError, ValueError, KeyError) as exc:
            row = dict(c, status="lookup_failed", error=str(exc)[:240])
        rows.append(row)
        print(c["package"], c["version"], row["status"], flush=True)
    (out / "debian-source-lookup.json").write_text(json.dumps({
        "review_status": "incomplete", "sources": rows,
        "inventory_sha256": hashlib.sha256((out / "inventory.json").read_bytes()).hexdigest()}, indent=2) + "\n")
    print("Base source additions:", len(rows), "Debian;", len(delta) - len(rows), "Alpine")


if __name__ == "__main__":
    main(*(Path(p) for p in sys.argv[1:]))
