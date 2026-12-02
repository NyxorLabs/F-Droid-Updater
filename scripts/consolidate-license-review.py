#!/usr/bin/env python3
"""Bind and consolidate preliminary source review evidence; not release approval."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tomllib

REV = "2a4420d7e9367b960872e92ec3f0c493e2d47f89"
RUNS = {"evidence": 46927150975, "review": 46931909157,
        "inputs": 46935366364, "exceptions": 46935807952}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_text())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def index(rows, *fields):
    result = {}
    for row in rows:
        key = tuple(row[field] for field in fields)
        require(key not in result, "Duplicate record: " + repr(key))
        result[key] = row
    return result


def main(root, out):
    e, r, i, x = [root / name for name in RUNS]
    inv_path = e / "runtime/inventory.json"
    inv = read(inv_path)
    for folder in (e, r, i, x):
        require((folder / "source-commit.txt").read_text().strip() == REV,
                "Unexpected candidate revision")
        require((folder / "candidate-checksums.txt").read_bytes() ==
                (e / "candidate-checksums.txt").read_bytes(), "Candidate checksum mismatch")
    d_path, a_path = [e / name for name in ("debian-source-lookup.json", "alpine-source-lookup.json")]
    d, a = read(d_path), read(a_path)
    require(d["inventory_sha256"] == a["inventory_sha256"] == sha(inv_path), "Inventory binding mismatch")
    dp = read(r / "debian-file-probes.json")
    require(dp["lookup_sha256"] == sha(d_path), "Debian probe binding mismatch")
    dk = ("package", "version")
    deb = index([c for c in inv["source_candidates"] if c["distribution"] == "debian"], *dk)
    resolved = index(d["sources"], *dk)
    require(deb.keys() == resolved.keys() and all(v.get("files") for v in resolved.values()),
            "Debian source coverage mismatch")
    hashes = {f["sha1"] for v in resolved.values() for f in v["files"]}
    probes = index(dp["files"], "sha1")
    require({k[0] for k in probes} == hashes and all(v["status"] == "range_reachable" for v in probes.values()),
            "Debian file coverage mismatch")

    ak = ("origin", "version", "commit")
    alp = index([c for c in inv["source_candidates"] if c["distribution"] == "alpine"], *ak)
    recipes = index(a["sources"], *ak)
    orig, exc = read(i / "alpine-inputs.json"), read(x / "alpine-exceptions.json")
    require(orig["lookup_sha256"] == exc["lookup_sha256"] == sha(a_path), "Alpine input binding mismatch")
    initial, overrides = index(orig["sources"], *ak), index(exc["sources"], *ak)
    require(alp.keys() == recipes.keys() == initial.keys(), "Alpine coverage mismatch")
    require(set(overrides) == {k for k, v in initial.items() if v["status"] in ("partial", "manual_review")},
            "Exception review scope mismatch")
    merged = dict(initial)
    merged.update(overrides)
    counts = dict(Counter(v["status"] for v in merged.values()))
    require(set(counts) <= {"checksum_list_verified", "reviewed_meta_recipe_no_external_sources", "missing_build_commit"},
            "Unresolved Alpine review")
    for k, row in merged.items():
        if row["status"] == "checksum_list_verified":
            require(recipes[k]["status"] == "recipe_version_matches" and row["files"] and
                    all(f["status"] in ("sha512_verified", "recipe_content_sha512_verified") for f in row["files"]),
                    "Unverified Alpine source")
        if row["status"] == "missing_build_commit":
            require(recipes[k]["status"] == "missing_build_commit" and
                    (row["origin"] == "nginx" or row["origin"].startswith("nginx-module-")),
                    "Unexpected missing build commit")

    nginx = read(r / "nginx/report.json")
    require(nginx["inventory_sha256"] == sha(inv_path) and nginx["package_versions_match"], "Nginx binding mismatch")
    require({v["component"] for v in nginx["files"]} == {"nginx", "nginx-acme", "njs", "quickjs"},
            "Nginx component coverage mismatch")
    for v in nginx["files"]:
        require(v["status"] == "sha512_verified" and
                hashlib.sha512((r / "nginx" / v["name"]).read_bytes()).hexdigest() == v["expected_sha512"],
                "Nginx archive checksum mismatch")
    require(sha(r / "nginx/pkg-oss.tar.gz") == nginx["packaging_archive"]["sha256"], "Packaging archive mismatch")
    crates = read(i / "acme-crates.json")
    require(crates["lock_sha256"] == sha(i / "Cargo.lock"), "Cargo.lock binding mismatch")
    lock = index(tomllib.loads((i / "Cargo.lock").read_text())["package"], "name", "version")
    cr = index(crates["packages"], "name", "version")
    require(lock.keys() == cr.keys(), "Crate coverage mismatch")
    for k, v in cr.items():
        require(v["source"] == lock[k].get("source") and v["checksum"] == lock[k].get("checksum") and
                v["status"] == ("sha256_verified" if v["source"] else "local_or_workspace"), "Unverified crate")
    require(not inv["missing_debian_copyright_paths"], "Missing Debian copyright paths")
    manifest = {
        "candidate_version": "2.0.0-rc.3.4", "source_commit": REV, "review_runs": RUNS,
        "inventory_sha256": sha(inv_path), "images": inv["images"],
        "candidate_archive_checksums": (e / "candidate-checksums.txt").read_text().splitlines(),
        "counts": {"debian_binary_packages": len(inv["debian_packages"]),
                   "debian_source_packages": len(deb), "debian_reachable_files": len(probes),
                   "alpine_binary_packages": len(inv["alpine_packages"]),
                   "alpine_input_review": counts, "nginx_verified_archives": len(nginx["files"]),
                   "acme_verified_registry_crates": sum(v["status"] == "sha256_verified" for v in cr.values())},
        "review_status": "incomplete", "publication_approved": False,
        "remaining": ["Review full build inputs, file-level notices and exact base-image/layer build provenance.",
                      "Collect missing Alpine and Rust notices; review androguard installed file scope.",
                      "Establish a durable corresponding-source offer bound to registry digests.",
                      "Confirm contribution and mirrored APK redistribution rights.",
                      "Build and test the actual stable candidate; do not reuse RC evidence for changed images."]
    }
    out.mkdir(parents=True, exist_ok=False)
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    (out / "alpine-merged-review.json").write_text(json.dumps(list(merged.values()), indent=2) + "\n")
    for folder in (e, r, i, x):
        shutil.copytree(folder, out / folder.name)
    (out / "README.txt").write_text(
        "Preliminary source review of F-Droid Updater RC.3.4.\n"
        "Debian HTTP range checks are not complete download or hash verification.\n"
        "Alpine and Rust checks do not prove complete corresponding source or notices.\n"
        "Actions artifacts expire. No public binary publication is approved.\n"
        "See manifest.json and the original reports.\n")
    print("Consolidated review counts:", json.dumps(manifest["counts"], sort_keys=True))
    print("Publication approved: false")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
