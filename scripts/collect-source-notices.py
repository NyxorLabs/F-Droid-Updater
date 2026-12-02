#!/usr/bin/env python3
"""Collect candidate license/notice texts from already identified source inputs.

No upstream code is executed or extracted into the filesystem. File names alone
cannot establish that all relevant copyright or license obligations are covered.
"""
import argparse
from collections import Counter
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import re
import tarfile
import time
import tomllib
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
import zipfile

HOSTS = {"raw.githubusercontent.com", "distfiles.alpinelinux.org",
         "chromium.googlesource.com", "static.crates.io"}
LIMIT = 256 * 1024**2
TEXT_LIMIT = 1024**2
NOTICE = re.compile(r"^(?:licen[cs]e|copying|copyright|notice|licence|unlicense|authors|patents)(?:$|[._ -].*)", re.I)


def safe_name(name):
    parts = PurePosixPath(name).parts
    return bool(parts and not name.startswith("/") and ".." not in parts
                and "\\" not in name and "\x00" not in name)


def is_notice(name):
    return safe_name(name) and bool(NOTICE.fullmatch(PurePosixPath(name).name))


def read_bounded(stream, size):
    if size > TEXT_LIMIT:
        raise ValueError("Notice exceeds size limit")
    data = stream.read(TEXT_LIMIT + 1)
    if len(data) > TEXT_LIMIT:
        raise ValueError("Notice exceeds size limit")
    return data


def archive_notices(raw):
    """Read candidate texts and root Cargo manifest without unpacking."""
    notices, cargo = {}, None
    if zipfile.is_zipfile(io.BytesIO(raw)):
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            for m in z.infolist():
                if not m.is_dir() and is_notice(m.filename):
                    with z.open(m) as stream:
                        notices[m.filename] = read_bounded(stream, m.file_size)
    else:
        with tarfile.open(fileobj=io.BytesIO(raw), mode="r:*") as t:
            for m in t:
                if not m.isfile() or not safe_name(m.name):
                    continue
                if is_notice(m.name):
                    with t.extractfile(m) as stream:
                        notices[m.name] = read_bounded(stream, m.size)
                elif len(PurePosixPath(m.name).parts) == 2 and PurePosixPath(m.name).name == "Cargo.toml":
                    with t.extractfile(m) as stream:
                        cargo = tomllib.loads(read_bounded(stream, m.size).decode()).get("package", {})
                if len(notices) > 4000 or sum(len(v) for v in notices.values()) > 32*1024**2:
                    raise ValueError("Notice collection limit exceeded")
    metadata = {k: cargo.get(k) for k in ("name", "version", "license", "license-file")} if cargo else {}
    return notices, metadata


def fetch(url, algo, expected, deadline, budget):
    if urlsplit(url).scheme != "https" or urlsplit(url).hostname not in HOSTS:
        raise ValueError("Source URL outside allowed hosts")
    req = Request(url, headers={"User-Agent": "NyxorLabs/F-Droid-Updater/license-notices"})
    data = bytearray()
    digest = hashlib.new(algo)
    with urlopen(req, timeout=20) as r:
        if urlsplit(r.geturl()).scheme != "https" or urlsplit(r.geturl()).hostname not in HOSTS:
            raise ValueError("Unexpected final source host")
        while True:
            if time.monotonic() >= deadline or budget[0] <= 0:
                raise ValueError("Review budget exhausted")
            chunk = r.read(1024*1024)
            if not chunk:
                break
            data.extend(chunk)
            digest.update(chunk)
            budget[0] -= len(chunk)
            if len(data) > LIMIT or budget[0] < 0:
                raise ValueError("Download limit exceeded")
    if digest.hexdigest() != expected:
        raise ValueError("Source checksum differs from reviewed input")
    return bytes(data)


def record(out, component, name, raw, expected, algo):
    if hashlib.new(algo, raw).hexdigest() != expected:
        raise ValueError("Source digest mismatch")
    notices, metadata = archive_notices(raw)
    saved = []
    for path, data in sorted(notices.items()):
        digest = hashlib.sha256(data).hexdigest()
        target = out / "texts" / (digest + ".txt")
        target.write_bytes(data)
        saved.append({"archive_path": path, "sha256": digest, "file": "texts/" + target.name})
    return {"component": component, "archive": name, "digest_algorithm": algo,
            "source_digest": expected, "notices": saved, "metadata": metadata,
            "status": "notice_candidates_collected" if saved else "no_named_notice_found"}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("review", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--budget-seconds", type=int, default=1200)
    args = p.parse_args()
    root, out = args.review, args.output
    out.mkdir(exist_ok=False)
    (out / "texts").mkdir()
    manifest = json.loads((root / "manifest.json").read_text())
    if manifest["publication_approved"] or manifest["source_commit"] != "2a4420d7e9367b960872e92ec3f0c493e2d47f89":
        raise ValueError("Unexpected audit candidate")
    tasks = []
    for row in json.loads((root / "alpine-merged-review.json").read_text()):
        for f in row["files"]:
            name = f["name"]
            if not re.search(r"\.(?:tar\.(?:gz|bz2|xz|zst)|tgz|tbz2|zip|crate)$", name, re.I):
                continue
            expected = f.get("archive_sha512") if f["status"] == "recipe_content_sha512_verified" else f.get("sha512")
            tasks.append(("alpine/" + row["origin"], name, f["url"], "sha512", expected, None))
    nginx = json.loads((root / "review/nginx/report.json").read_text())
    for f in nginx["files"]:
        tasks.append(("nginx/" + f["component"], f["name"], None, "sha512", f["expected_sha512"],
                      root / "review/nginx" / f["name"]))
    packaging = nginx["packaging_archive"]
    tasks.append(("nginx/packaging", "pkg-oss.tar.gz", None, "sha256", packaging["sha256"],
                  root / "review/nginx/pkg-oss.tar.gz"))
    for f in json.loads((root / "inputs/acme-crates.json").read_text())["packages"]:
        if f["status"] == "sha256_verified":
            tasks.append(("rust/" + f["name"] + "/" + f["version"], f["name"] + ".crate",
                          f["url"], "sha256", f["checksum"], None))
    rows = []
    deadline = time.monotonic() + args.budget_seconds
    budget = [2*1024**3]
    for i, (component, name, url, algo, expected, path) in enumerate(tasks, 1):
        try:
            if not expected:
                raise ValueError("Missing prior source checksum")
            if time.monotonic() >= deadline:
                raise ValueError("Review time budget exhausted")
            raw = path.read_bytes() if path else fetch(url, algo, expected, deadline, budget)
            result = record(out, component, name, raw, expected, algo)
        except (OSError, ValueError, tarfile.TarError, zipfile.BadZipFile, RuntimeError) as exc:
            result = {"component": component, "archive": name, "status": "manual_review",
                      "error": str(exc)[:240]}
        rows.append(result)
        print(f"Notices {i}/{len(tasks)} {component}: {result['status']}", flush=True)
    counts = dict(Counter(r["status"] for r in rows))
    report = {"review_status": "incomplete", "publication_approved": False,
              "candidate_manifest_sha256": hashlib.sha256((root / "manifest.json").read_bytes()).hexdigest(),
              "counts": counts, "unique_texts": len(list((out / "texts").iterdir())), "archives": rows,
              "limitations": ["Candidate filenames are not proof of complete notices.",
                              "Patches, recipes, source headers, nonarchive inputs and custom license-file paths require review.",
                              "Missing named notices are not evidence of no license obligation.",
                              "No binary distribution authorization is implied."]}
    (out / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print("Notice collection:", json.dumps(counts, sort_keys=True), flush=True)
    print("Unique notice texts:", report["unique_texts"], flush=True)


if __name__ == "__main__":
    main()
