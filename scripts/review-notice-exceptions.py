#!/usr/bin/env python3
"""Preserve exact source inputs for the four named-notice gaps.

Source files are inspected as data. A detected header is a review lead, not
a license conclusion. No upstream code is executed or extracted on disk.
"""
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import re
import sys
import tarfile
import time

spec = importlib.util.spec_from_file_location("notices", Path(__file__).with_name("collect-source-notices.py"))
notices = importlib.util.module_from_spec(spec)
spec.loader.exec_module(notices)

TARGETS = {
    ("alpine/ca-certificates", "ca-certificates-20261020.tar.bz2"),
    ("alpine/freetype", "ft2demos-2.14.3.tar.xz"),
    ("alpine/tzdata", "posixtz-0.5.tar.xz"),
    ("rust/http-serde/2.1.1", "http-serde.crate"),
}
MARKER = re.compile(rb"copyright|SPDX-License-Identifier|public domain|permission is hereby granted|licensed under|Mozilla Public License|FreeType Project License|all rights reserved|redistribution and use", re.I)


def inspect(raw):
    members, leads = [], []
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:*") as t:
        for m in t:
            if not m.isfile():
                continue
            if len(members) >= 10000:
                raise ValueError("Too many members")
            if not notices.safe_name(m.name):
                raise ValueError("Unsafe member name")
            members.append({"path": m.name, "size": m.size})
            if m.size > 2 * 1024**2:
                continue
            with t.extractfile(m) as stream:
                data = stream.read(2*1024**2 + 1)
            if b"\x00" in data[:4096]:
                continue
            matches = []
            for n, line in enumerate(data.splitlines(), 1):
                if MARKER.search(line):
                    matches.append({"line": n, "text": line.decode("utf-8", "replace")[:500]})
                    if len(matches) == 30:
                        break
            if matches:
                leads.append({"path": m.name, "sha256": hashlib.sha256(data).hexdigest(),
                              "matches": matches})
    return members, leads


def main(root, prior, out):
    out.mkdir(exist_ok=False)
    (out / "sources").mkdir()
    manifest = (root / "manifest.json").read_bytes()
    report = json.loads((prior / "report.json").read_text())
    assert report["candidate_manifest_sha256"] == hashlib.sha256(manifest).hexdigest()
    assert (prior / "candidate-manifest.json").read_bytes() == manifest
    gaps = {(r["component"], r["archive"]): r for r in report["archives"]
            if r["status"] == "no_named_notice_found"}
    assert set(gaps) == TARGETS
    inventory = json.loads((root / "evidence/runtime/inventory.json").read_text())
    alp = json.loads((root / "alpine-merged-review.json").read_text())
    crate = next(r for r in json.loads((root / "inputs/acme-crates.json").read_text())["packages"]
                 if r["name"] == "http-serde" and r["version"] == "2.1.1")
    rows = []
    for component, archive in sorted(TARGETS):
        row = dict(gaps[(component, archive)])
        if component.startswith("alpine/"):
            origin = component.split("/")[1]
            recipe = next(r for r in alp if r["origin"] == origin)
            f = next(f for f in recipe["files"] if f["name"] == archive)
            url, algo, expected = f["url"], "sha512", f["sha512"]
            row["installed_packages"] = [p for p in inventory["alpine_packages"] if p["origin"] == origin]
            p = root / "evidence/alpine-recipes" / f"{origin}-{recipe['commit']}.APKBUILD"
            (out / (origin + ".APKBUILD")).write_bytes(p.read_bytes())
        else:
            url, algo, expected = crate["url"], "sha256", crate["checksum"]
        assert row["source_digest"] == expected and row["digest_algorithm"] == algo
        raw = notices.fetch(url, algo, expected, time.monotonic() + 120, [32*1024**2])
        filename = "http-serde-2.1.1.crate" if component.startswith("rust/") else archive
        (out / "sources" / filename).write_bytes(raw)
        members, leads = inspect(raw)
        row.update(source_url=url, retained_source="sources/" + filename,
                   source_sha256=hashlib.sha256(raw).hexdigest(), members=members,
                   header_leads=leads, status="retained_for_manual_review")
        rows.append(row)
        print(component, "members:", len(members), "header leads:", len(leads), flush=True)
    (out / "report.json").write_text(json.dumps({
        "candidate_manifest_sha256": hashlib.sha256(manifest).hexdigest(),
        "publication_approved": False, "review_status": "incomplete", "sources": rows,
        "limitations": ["Header matches are leads, not complete copyright or license conclusions.",
                        "Review build-only versus installed file scope, and omitted upstream license texts.",
                        "Retained sources are temporary evidence, not durable public corresponding source."]}, indent=2) + "\n")


if __name__ == "__main__":
    main(*(Path(p) for p in sys.argv[1:]))
