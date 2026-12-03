#!/usr/bin/env python3
"""Retry failed packages from the exact previous review and merge verified evidence."""
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import time

spec = importlib.util.spec_from_file_location("verify", Path(__file__).with_name("verify-debian-source-content.py"))
verify = importlib.util.module_from_spec(spec)
spec.loader.exec_module(verify)


def main(root, previous, shards, out):
    manifest_hash = hashlib.sha256((root / "stable-manifest.json").read_bytes()).hexdigest()
    prior = json.loads(previous.read_text())
    known = {(p["package"], p["version"]): p for p in verify.load_packages(root)}
    results = {}
    out.mkdir(exist_ok=False)
    (out / "dsc").mkdir()
    assert len(prior["shards"]) == 4 and prior["publication_approved"] is False
    for s in prior["shards"]:
        assert s["stable_manifest_sha256"] == manifest_hash and s["source_commit"] == verify.REV
        for p in s["packages"]:
            k = (p["package"], p["version"])
            assert k not in results and k in known
            results[k] = p
    assert results.keys() == known.keys()
    pending = [k for k,p in results.items() if p["status"] != "complete_file_hashes_verified"]
    assert len(pending) == 16 and prior["verified_packages"] == 286
    # Retain exact previously verified DSC files and verify their identity again.
    for folder in shards.iterdir():
        for path in (folder / "dsc").glob("*.dsc"):
            raw = path.read_bytes()
            assert hashlib.sha1(raw).hexdigest() == path.stem
            (out / "dsc" / path.name).write_bytes(raw)
    deadline, budget, cache = time.monotonic() + 1200, [8*1024**3], {}
    for i,k in enumerate(sorted(pending), 1):
        p = known[k]
        row = dict(package=k[0], version=k[1])
        try:
            row.update(files=verify.verify_package(p, out, deadline, budget, cache),
                       status="complete_file_hashes_verified")
        except (OSError, ValueError) as exc:
            row.update(status="failed", error=str(exc)[:1000])
        results[k] = row
        print(f"Retry {i}/{len(pending)} {k[0]}: {row['status']} {row.get('error','')}", flush=True)
    hashes, complete = set(), True
    for k,row in results.items():
        if row["status"] != "complete_file_hashes_verified":
            complete = False
            continue
        expected = {f["sha1"] for f in known[k]["files"]}
        actual = {f["sha1"] for f in row["files"]}
        assert expected == actual
        for f in row["files"]:
            assert verify.SHA256.fullmatch(f["sha256"]) and f["bytes"] > 0
            if f["status"] == "dsc_snapshot_sha1_verified":
                assert hashlib.sha256((out/"dsc"/(f["sha1"]+".dsc")).read_bytes()).hexdigest() == f["sha256"]
            else:
                assert f["status"] in ("full_sha256_verified", "snapshot_extra_sha1_verified")
        hashes.update(actual)
    count = sum(r["status"] == "complete_file_hashes_verified" for r in results.values())
    report = {"source_commit": verify.REV, "stable_manifest_sha256": manifest_hash,
              "previous_report_sha256": hashlib.sha256(previous.read_bytes()).hexdigest(),
              "verified_packages": count, "unique_verified_files": len(hashes),
              "all_file_hashes_verified": complete and count == 302 and len(hashes) == 972,
              "publication_approved": False, "packages": list(results.values()),
              "limitations": ["DSC-declared payloads checked against SHA1 and SHA256; extra Snapshot files against SHA1 with observed SHA256 recorded.",
                              "DSC signatures not authenticated; payloads not retained; complete corresponding-source obligations remain."]}
    (out / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print("Debian verified packages:", count, "/ 302")
    print("Debian unique verified files:", len(hashes), "/ 972")


if __name__ == "__main__":
    main(*(Path(p) for p in sys.argv[1:]))
