#!/usr/bin/env python3
"""Prepare a release-asset draft for one exact audited candidate, not approval."""
import csv
import hashlib
import json
from pathlib import Path
import re
import shutil
import sys
from urllib.parse import urlsplit

REVISION = "2a4420d7e9367b960872e92ec3f0c493e2d47f89"
HOSTS = {"snapshot.debian.org", "raw.githubusercontent.com", "distfiles.alpinelinux.org",
         "chromium.googlesource.com", "static.crates.io", "nginx.org", "github.com"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_text())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source_row(component, version, name, url, algo, digest, status, retained=""):
    require(isinstance(digest, str) and re.fullmatch(r"[a-f0-9]+", digest)
            and len(digest) == {"sha1": 40, "sha256": 64, "sha512": 128}[algo],
            "Invalid source checksum")
    require(urlsplit(url).scheme == "https" and urlsplit(url).hostname in HOSTS,
            "Unexpected source URL")
    require(all("\t" not in v and "\n" not in v and "\r" not in v
                for v in (component, version, name, url, retained)), "Invalid index field")
    return dict(component=component, version=version, filename=name, url=url,
                digest_algorithm=algo, digest=digest, verification=status, retained=retained)


def main(root, notices, exceptions, out):
    manifest_path = root / "manifest.json"
    manifest = read(manifest_path)
    require(manifest["source_commit"] == REVISION and not manifest["publication_approved"],
            "Unexpected candidate identity")
    for p in (notices, exceptions):
        require((p / "candidate-manifest.json").read_bytes() == manifest_path.read_bytes(),
                "Notice candidate mismatch")
        require(read(p / "report.json")["candidate_manifest_sha256"] == sha(manifest_path),
                "Notice report binding mismatch")
    out.mkdir(exist_ok=False)
    for name in ("sources", "notices", "recipes", "reports"):
        (out / name).mkdir()
    shutil.copyfile(manifest_path, out / "candidate-manifest.json")
    shutil.copyfile(root / "evidence/project-source.tar.gz", out / "sources/project-source.tar.gz")
    for p in (root / "evidence/alpine-recipes").glob("*.APKBUILD"):
        shutil.copyfile(p, out / "recipes" / p.name)
    for name in ("debian-notices.tar.gz", "alpine-notices.tar.gz", "inventory.json"):
        shutil.copyfile(root / "evidence/runtime" / name, out / "notices" / name)
    shutil.copytree(notices / "texts", out / "notices/texts")
    for label, src in (("notice-report", notices / "report.json"),
                       ("notice-exceptions", exceptions / "report.json"),
                       ("debian-source-lookup", root / "evidence/debian-source-lookup.json"),
                       ("debian-file-probes", root / "review/debian-file-probes.json"),
                       ("alpine-source-lookup", root / "evidence/alpine-source-lookup.json"),
                       ("alpine-inputs", root / "alpine-merged-review.json"),
                       ("nginx", root / "review/nginx/report.json"),
                       ("acme-crates", root / "inputs/acme-crates.json")):
        shutil.copyfile(src, out / "reports" / (label + ".json"))
    shutil.copyfile(root / "inputs/Cargo.lock", out / "recipes/Cargo.lock")
    shutil.copyfile(root / "evidence/base-images.txt", out / "recipes/base-images.txt")
    rows = []
    probes = {v["sha1"]: v for v in read(root / "review/debian-file-probes.json")["files"]}
    for p in read(root / "evidence/debian-source-lookup.json")["sources"]:
        for v in p["files"]:
            require(probes[v["sha1"]]["status"] == "range_reachable", "Unverified Debian availability")
            rows.append(source_row("debian/" + p["package"], p["version"], v["name"] or v["sha1"],
                                   probes[v["sha1"]]["url"], "sha1", v["sha1"], "http_range_only"))
    retained = {}
    for p in read(exceptions / "report.json")["sources"]:
        rel = p["retained_source"]
        require(re.fullmatch(r"sources/[A-Za-z0-9_.+-]+", rel), "Unsafe retained path")
        src = exceptions / rel
        require(sha(src) == p["source_sha256"], "Retained archive checksum mismatch")
        shutil.copyfile(src, out / rel)
        retained[(p["component"], p["archive"])] = rel
    for p in read(root / "alpine-merged-review.json"):
        for v in p["files"]:
            special = v["status"] == "recipe_content_sha512_verified"
            require(v["status"] in ("sha512_verified", "recipe_content_sha512_verified"),
                    "Unverified Alpine source")
            rows.append(source_row("alpine/" + p["origin"], p["version"], v["name"], v["url"],
                                   "sha512", v["archive_sha512"] if special else v["sha512"],
                                   "archive_seen_content_verified" if special else "full_sha512_verified",
                                   retained.get(("alpine/" + p["origin"], v["name"]), "")))
    n = read(root / "review/nginx/report.json")
    for v in n["files"]:
        src = root / "review/nginx" / v["name"]
        rel = "sources/" + v["name"]
        shutil.copyfile(src, out / rel)
        rows.append(source_row("nginx/" + v["component"], "see packaging revision", v["name"],
                               v["url"], "sha512", v["expected_sha512"], "full_sha512_verified", rel))
    v = n["packaging_archive"]
    shutil.copyfile(root / "review/nginx/pkg-oss.tar.gz", out / "sources/pkg-oss.tar.gz")
    rows.append(source_row("nginx/packaging", n["pkg_oss_revision"], "pkg-oss.tar.gz", v["url"],
                           "sha256", v["sha256"], "downloaded_pinned_revision", "sources/pkg-oss.tar.gz"))
    for v in read(root / "inputs/acme-crates.json")["packages"]:
        if v["status"] == "sha256_verified":
            component = "rust/" + v["name"] + "/" + v["version"]
            rows.append(source_row(component, v["version"], v["name"] + "-" + v["version"] + ".crate",
                                   v["url"], "sha256", v["checksum"], "full_sha256_verified",
                                   retained.get((component, v["name"] + ".crate"), "")))
    for row in rows:
        if row["retained"]:
            digest = hashlib.new(row["digest_algorithm"], (out / row["retained"]).read_bytes()).hexdigest()
            require(digest == row["digest"], "Retained source digest mismatch")
    rows.sort(key=lambda r: (r["component"], r["version"], r["filename"], r["digest"]))
    (out / "source-index.json").write_text(json.dumps(rows, indent=2, ensure_ascii=False) + "\n")
    with (out / "source-index.tsv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), delimiter="\t")
        writer.writeheader()
        writer.writerows(rows)
    (out / "README.md").write_text(
        "# Preliminary source materials / Предварительный комплект исходников\n\n"
        "Candidate: 2.0.0-rc.3.4, Git revision " + REVISION + ".\n\n"
        "This bundle describes a separately built review candidate, NOT the currently distributed RC image "
        "or a stable release. It is not approval to publish containers. See candidate-manifest.json.\n\n"
        "Комплект относится к отдельно собранному проверочному образу, а не к опубликованной RC или Stable. "
        "Это не подтверждение полного соблюдения лицензий.\n\n"
        "- sources/: retained project and selected third-party archives.\n"
        "- recipes/: pinned Alpine APKBUILD, base-image references and Cargo.lock.\n"
        "- notices/: installed notice archives, collected texts and package inventory.\n"
        "- reports/: detailed source and notice checks, including unresolved gaps.\n"
        "- source-index.json / .tsv: exact external source file locations, digests and verification levels.\n\n"
        "Debian entries record HTTP range availability and Snapshot SHA-1 identities, not full verified downloads. "
        "Alpine libyuv uses recipe content verification rather than a stable compressed-archive checksum. "
        "Review reports and complete file-level obligations, all distributed layers and stable-image provenance "
        "before use as a corresponding-source offer. External links must remain accessible while required; "
        "mirror unavailable sources and update the directions. GitHub Actions artifacts expire.\n\n"
        "Для проверки самого комплекта: sha256sum -c SHA256SUMS.\n")
    files = sorted(p for p in out.rglob("*") if p.is_file())
    (out / "SHA256SUMS").write_text("".join(sha(p) + "  " + p.relative_to(out).as_posix() + "\n" for p in files))
    print("Source index records:", len(rows))
    print("Retained source archives:", len(list((out / "sources").iterdir())))
    print("Bundle files:", len(files))
    print("Publication approved: false")


if __name__ == "__main__":
    main(*(Path(p) for p in sys.argv[1:]))
