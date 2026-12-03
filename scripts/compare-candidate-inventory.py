#!/usr/bin/env python3
"""Compare stable candidate to reviewed RC package and notice evidence.
A match permits evidence reuse review, not binary publication or license clearance.
"""
import hashlib
import json
from pathlib import Path
import sys
import tarfile


def inventory(path):
    return json.loads((path / "inventory.json").read_text())


def notices(path):
    result = {}
    with tarfile.open(path, "r:gz") as t:
        for m in t:
            if m.isfile():
                with t.extractfile(m) as stream:
                    digest = hashlib.file_digest(stream, "sha256").hexdigest()
                result[m.name] = ["file", digest, m.mode]
            elif m.issym() or m.islnk():
                result[m.name] = ["link", m.linkname, m.mode]
    return result


def compare(old, new):
    return {"added": sorted(set(new) - set(old)),
            "removed": sorted(set(old) - set(new)),
            "changed": sorted(k for k in old.keys() & new.keys() if old[k] != new[k])}


def main(old, new, output):
    a, b = inventory(old), inventory(new)
    report = {"publication_approved": False, "review_status": "incomplete", "differences": {}}
    for key in ("debian_packages", "alpine_packages"):
        report["differences"][key] = compare(
            {p["package"]: p for p in a[key]}, {p["package"]: p for p in b[key]})
    for key in ("debian-notices.tar.gz", "alpine-notices.tar.gz"):
        report["differences"][key] = compare(notices(old / key), notices(new / key))
    report["missing_debian_copyright_paths"] = b["missing_debian_copyright_paths"]
    report["matches_reviewed_package_and_notice_evidence"] = (
        not report["missing_debian_copyright_paths"] and
        not any(v for group in report["differences"].values() for v in group.values()))
    report["limitations"] = ["Matching runtime inventory and notice contents do not prove all build inputs or layer provenance.",
                             "Review exact stable sources, notices and registry digests before public distribution."]
    output.write_text(json.dumps(report, indent=2) + "\n")
    for key, group in report["differences"].items():
        print(key, {k: len(v) for k, v in group.items()})
    print("Candidate package and notice evidence matches:", report["matches_reviewed_package_and_notice_evidence"])


if __name__ == "__main__":
    main(*(Path(p) for p in sys.argv[1:]))
