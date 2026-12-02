#!/usr/bin/env python3
"""Verify the known Nginx 1.30.8 packaging source lead against audited versions."""
import argparse
import hashlib
import json
from pathlib import Path
import re
from urllib.request import Request, urlopen
from urllib.parse import urlsplit

REVISION = "75d67b27b6adcc57b87f6ef51a74881683aeddf5"
BASE = "https://raw.githubusercontent.com/nginx/pkg-oss/" + REVISION + "/"
EXPECTED = {
    "nginx": "1.30.8-r1", "nginx-module-acme": "1.30.8.0.4.2-r1",
    "nginx-module-njs": "1.30.8.1.0.2-r1",
    "nginx-module-geoip": "1.30.8-r1", "nginx-module-image-filter": "1.30.8-r1",
    "nginx-module-xslt": "1.30.8-r1",
}
ARCHIVES = [
    ("nginx", "nginx-1.30.8.tar.gz", "https://nginx.org/download/nginx-1.30.8.tar.gz"),
    ("nginx-acme", "nginx-acme-0.4.2.tar.gz",
     "https://github.com/nginx/nginx-acme/releases/download/v0.4.2/nginx-acme-0.4.2.tar.gz"),
    ("njs", "njs-1.0.2.tar.gz",
     "https://github.com/nginx/njs/releases/download/1.0.2/njs-1.0.2.tar.gz"),
    ("quickjs", "quickjs-2025.09.13-fa628f8c523ecac8ce560c081411e91fcaba2d20.tar.gz",
     "https://github.com/bellard/quickjs/archive/fa628f8c523ecac8ce560c081411e91fcaba2d20.tar.gz"),
]
HOSTS = {"raw.githubusercontent.com", "nginx.org", "github.com",
         "release-assets.githubusercontent.com", "objects.githubusercontent.com",
         "codeload.github.com"}
MAX_BYTES = 128 * 1024 * 1024


def fetch(url, limit):
    with urlopen(Request(url, headers={"User-Agent": "NyxorLabs/license-review"}), timeout=30) as r:
        dest = urlsplit(r.geturl())
        if dest.scheme != "https" or dest.hostname not in HOSTS:
            raise ValueError("Unexpected final source host")
        data = r.read(limit + 1)
        if len(data) > limit:
            raise ValueError("Source exceeds size limit")
        if not data:
            raise ValueError("Empty response")
        return data


def checksum(text, filename):
    hits = [m.group(1).lower() for line in text.splitlines()
            if (m := re.fullmatch(r"([0-9a-fA-F]{128})[ \t]+\*?" + re.escape(filename), line.strip()))]
    if len(set(hits)) != 1:
        raise ValueError("Missing or ambiguous SHA512: " + filename)
    return hits[0]


def versions_match(inventory):
    rows = {p["package"]: p["version"] for p in inventory["alpine_packages"]
            if p["package"] == "nginx" or p["package"].startswith("nginx-module-")}
    return rows == EXPECTED


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inventory", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    inventory = json.loads(args.inventory.read_text())
    out = args.output
    out.mkdir(parents=True, exist_ok=True)
    report = {"review_status": "incomplete", "pkg_oss_revision": REVISION,
              "pkg_oss_source": "https://github.com/nginx/pkg-oss/tree/" + REVISION,
              "inventory_sha256": hashlib.sha256(args.inventory.read_bytes()).hexdigest(),
              "package_versions_match": versions_match(inventory), "files": [],
              "remaining": ["Confirm exact base-image build provenance.",
                            "Review ACME Cargo.lock and generated vendor tree; retain crate notices.",
                            "Review all file-level licenses and applicable notices.",
                            "Version match and archive checksums do not prove exact binary provenance."]}
    if report["package_versions_match"]:
        for component, filename, url in ARCHIVES:
            row = {"component": component, "name": filename, "url": url}
            try:
                sums = fetch(BASE + "contrib/src/" + component + "/SHA512SUMS", 256 * 1024)
                (out / (component + "-SHA512SUMS.txt")).write_bytes(sums)
                expected = checksum(sums.decode(), filename)
                row["expected_sha512"] = expected
                data = fetch(url, MAX_BYTES)
                actual = hashlib.sha512(data).hexdigest()
                row["actual_sha512"] = actual
                row["status"] = "sha512_verified" if actual == expected else "checksum_mismatch"
                if actual == expected:
                    (out / filename).write_bytes(data)
                    row["size"] = len(data)
            except (OSError, ValueError) as exc:
                row["status"] = "failed"
                row["error"] = str(exc)[:240]
            report["files"].append(row)
        try:
            url = "https://github.com/nginx/pkg-oss/archive/" + REVISION + ".tar.gz"
            data = fetch(url, MAX_BYTES)
            (out / "pkg-oss.tar.gz").write_bytes(data)
            report["packaging_archive"] = {"url": url, "sha256": hashlib.sha256(data).hexdigest(),
                                           "status": "downloaded_pinned_revision"}
        except (OSError, ValueError) as exc:
            report["packaging_archive"] = {"status": "failed", "error": str(exc)[:240]}
    else:
        report["remaining"].append("Unexpected Nginx package versions; review new packaging revision.")
    (out / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print("Nginx package versions match:", report["package_versions_match"])
    print("Nginx source archives:", json.dumps({x["component"]: x["status"] for x in report["files"]}))


if __name__ == "__main__":
    main()
