#!/usr/bin/env python3
"""Bind a stable source-material draft to the tested image IDs, not registry digests."""
import hashlib
import json
from pathlib import Path
import shutil
import sys

REV = "71d28f7459d967338d031c47e01bea6c703181a1"


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def read(p):
    return json.loads(p.read_text())


def main(stable, prior, extra, out):
    assert (stable / "source-commit.txt").read_text().strip() == REV
    inv = read(stable / "runtime/inventory.json")
    comparison = read(stable / "comparison.json")
    assert comparison["matches_reviewed_package_and_notice_evidence"] and not comparison["publication_approved"]
    delta = read(extra / "inventory.json")
    assert delta["stable_inventory_sha256"] == sha(stable / "runtime/inventory.json")
    d = read(extra / "debian-source-lookup.json")
    a = read(extra / "alpine-source-lookup.json")
    inputs = read(extra / "alpine-inputs.json")
    assert d["inventory_sha256"] == a["inventory_sha256"] == sha(extra / "inventory.json")
    assert inputs["lookup_sha256"] == sha(extra / "alpine-source-lookup.json")
    dkeys = {(p["package"], p["version"]) for p in delta["source_candidates"] if p["distribution"] == "debian"}
    akeys = {(p["origin"], p["version"], p["commit"]) for p in delta["source_candidates"] if p["distribution"] == "alpine"}
    assert dkeys == {(p["package"], p["version"]) for p in d["sources"]}
    assert akeys == {(p["origin"], p["version"], p["commit"]) for p in a["sources"]} == {
        (p["origin"], p["version"], p["commit"]) for p in inputs["sources"]}
    unresolved = [p for p in d["sources"] if p["status"] != "range_reachable"]
    unresolved += [p for p in inputs["sources"] if p["status"] != "checksum_list_verified"]
    out.mkdir(exist_ok=False)
    # Preserve the old bundle and its original RC labels unmodified.
    old = prior / "source-materials-rc.3.4-review.tar.gz"
    shutil.copyfile(old, out / old.name)
    shutil.copytree(stable, out / "stable-evidence")
    shutil.copytree(extra, out / "base-layer-review")
    shutil.copyfile(stable / "project-source.tar.gz", out / "project-source-2.0.0.tar.gz")
    report = {
        "version": "2.0.0", "source_commit": REV, "stable_ci_run": 47112717242,
        "stable_image_archive_artifact": 15724900265,
        "images": inv["images"], "candidate_archive_checksums":
            (stable / "candidate-checksums.txt").read_text().splitlines(),
        "runtime_inventory_sha256": sha(stable / "runtime/inventory.json"),
        "prior_review_bundle_sha256": sha(old),
        "runtime_package_and_notice_evidence_matches": True,
        "base_source_additions": {"debian": len(dkeys), "alpine": len(akeys)},
        "base_source_unresolved": unresolved,
        "publication_approved": False,
        "review_status": "incomplete",
        "remaining": ["Complete review of original notices, actual build inputs and all distributed layers.",
                      "Ensure exact corresponding-source access, including Debian files not yet fully verified.",
                      "Confirm distribution rights and source remediation for earlier public RC images.",
                      "Bind approved public materials to actual registry manifest digests before distribution."]
    }
    (out / "stable-manifest.json").write_text(json.dumps(report, indent=2) + "\n")
    (out / "README.md").write_text(
        "# F-Droid Updater 2.0.0 — unpublished source-material draft\n\n"
        "The stable candidate was built and tested once in run 47112717242. "
        "Its exact project source is project-source-2.0.0.tar.gz. The stable manifest "
        "binds the local image IDs and the saved image archive checksums, not registry digests.\n\n"
        "The nested RC.3.4 source-material archive is the original, unchanged third-party review evidence. "
        "Its RC project source and RC image IDs do not identify the stable build. "
        "The final runtime package and notice records match; base-layer-review contains the additional "
        "older source identities and their verification results.\n\n"
        "Not a complete corresponding-source offer or release approval. "
        "Read stable-manifest.json for unresolved items and review limitations.\n")
    files = sorted(p for p in out.rglob("*") if p.is_file())
    (out / "SHA256SUMS").write_text("".join(sha(p) + "  " + p.relative_to(out).as_posix() + "\n" for p in files))
    print("Stable materials prepared; additional base source records:", len(dkeys) + len(akeys))
    print("Unresolved base source records:", len(unresolved))
    print("Publication approved: false")


if __name__ == "__main__":
    main(*(Path(p) for p in sys.argv[1:]))
