#!/usr/bin/env python3
"""Preserve reviewed source files from the exact 2.0.0 review archives on TrueNAS."""
import argparse
import fcntl
import subprocess
from urllib.error import HTTPError
from http.client import HTTPException
import hashlib
import io
import json
from pathlib import Path
import re
import shutil
import sys
import tarfile
import tempfile
import time
from urllib.parse import urlsplit
from urllib.request import Request, urlopen, HTTPRedirectHandler, build_opener

STABLE_SHA256 = "abdc34cc5b5c845993b927ba69fc4f597b2d34483774e923a4409ab18bbcff7d"
DEBIAN_REPORT_SHA256 = "ffb7a419f799b292248529a0a4eac0bb35aae879c677efaa51741f56f8623b16"
REV = "71d28f7459d967338d031c47e01bea6c703181a1"
HOSTS = {"snapshot.debian.org", "raw.githubusercontent.com", "distfiles.alpinelinux.org",
         "static.crates.io", "github.com", "nginx.org", "codeload.github.com",
         "release-assets.githubusercontent.com", "objects.githubusercontent.com"}
MAX_FILE = 2 * 1024**3


def require(ok, message):
    if not ok:
        raise ValueError(message)


def validate_url(url):
    u = urlsplit(url)
    require(u.scheme == "https" and u.hostname in HOSTS and not u.username and not u.password
            and u.port in (None, 443), "Unapproved source URL")


class Redirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        validate_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def member(tar, name):
    item = tar.getmember(name)
    require(item.isfile() and item.size <= MAX_FILE, "Unsafe retained member")
    return tar.extractfile(item)


def checked_copy(stream, target, row, budget):
    digest = hashlib.new(row["digest_algorithm"])
    size = 0
    expected = int(row.get("bytes") or 0)
    while True:
        chunk = stream.read(1024**2)
        if not chunk:
            break
        size += len(chunk)
        budget[0] -= len(chunk)
        require(size <= MAX_FILE and budget[0] >= 0 and (not expected or size <= expected),
                "Size or total download budget exceeded")
        digest.update(chunk)
        target.write(chunk)
    require(size > 0 and (not expected or size == expected), "Unexpected source size")
    require(digest.hexdigest() == row["digest"], "Source checksum mismatch")


def safe_segment(value):
    require(isinstance(value, str) and len(value) <= 255 and value not in ("", ".", "..")
            and re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.+~:@ -]*", value), "Unsafe output name")
    return value


def retrieve(tar, row, out, budget, offline):
    parts = [safe_segment(s) for s in row["component"].split("/")]
    path = out.joinpath(*parts, safe_segment(row["version"]), safe_segment(row["filename"]))
    algo = row["digest_algorithm"]
    require(algo in ("sha256", "sha512") and re.fullmatch(r"[a-f0-9]+", row["digest"])
            and len(row["digest"]) == hashlib.new(algo).digest_size * 2, "Invalid digest")
    require(path.parent.resolve().is_relative_to(out.resolve()) and not path.is_symlink(), "Unsafe destination")
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        require(path.is_file() and (not row.get("bytes") or path.stat().st_size == int(row["bytes"])), "Existing file size/type differs")
        with path.open("rb") as stream:
            require(hashlib.file_digest(stream, algo).hexdigest() == row["digest"], "Existing file differs")
        return "existing"
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        temp = Path(tmp.name)
        try:
            if row.get("retained"):
                with member(tar[row["retained_archive"]], row["retained"]) as raw:
                    checked_copy(raw, tmp, row, budget)
            else:
                require(not offline, "No retained copy")
                urls = [row["url"]]
                if row.get("snapshot_sha1"):
                    identity = row["snapshot_sha1"]
                    require(re.fullmatch(r"[a-f0-9]{40}", identity), "Invalid Snapshot identity")
                    urls.append("https://snapshot.debian.org/file/" + identity)
                errors = []
                urls = list(dict.fromkeys(urls))
                for attempt in range(3):
                    url = urls[attempt % len(urls)]
                    try:
                        validate_url(url)
                        time.sleep(0.75)
                        with build_opener(Redirect()).open(Request(url, headers={
                            "User-Agent": "NyxorLabs-F-Droid-Updater/source-access",
                            "Accept-Encoding": "identity"}), timeout=30) as src:
                            validate_url(src.geturl())
                            require(src.status == 200, "Unexpected HTTP response")
                            checked_copy(src, tmp, row, budget)
                        break
                    except (OSError, ValueError, HTTPException) as exc:
                        if isinstance(exc, HTTPError) and exc.code == 429:
                            raise
                        errors.append(str(exc))
                        tmp.seek(0)
                        tmp.truncate()
                        if budget[0] <= 0:
                            raise ValueError("Total download budget exhausted") from exc
                        if attempt < 2:
                            time.sleep(2 * (attempt + 1))
                else:
                    raise ValueError("; ".join(errors))
            tmp.flush()
            require(not path.exists(), "Output already exists")
            temp.rename(path)
        finally:
            temp.unlink(missing_ok=True)
    return "verified"



def index(stable, old, debian):
    manifest_raw = member(stable, "materials/stable-manifest.json").read()
    manifest = json.loads(manifest_raw)
    require(manifest["source_commit"] == REV and manifest["publication_approved"] is False,
            "Unexpected stable manifest")
    raw = member(debian, "debian-verification/report.json").read()
    require(hashlib.sha256(raw).hexdigest() == DEBIAN_REPORT_SHA256, "Debian report digest mismatch")
    d = json.loads(raw)
    require(d["source_commit"] == REV and d["publication_approved"] is False
            and d["stable_manifest_sha256"] == hashlib.sha256(manifest_raw).hexdigest()
            and d["all_file_hashes_verified"] and d["verified_packages"] == 302
            and d["unique_verified_files"] == 972, "Unexpected Debian report")
    rows = []
    for p in d["packages"]:
        require(p["status"] == "complete_file_hashes_verified", "Incomplete Debian package")
        for r in p["files"]:
            retained = "debian-verification/dsc/" + r["sha1"] + ".dsc" if r["status"] == "dsc_snapshot_sha1_verified" else ""
            rows.append(dict(component="debian/"+p["package"], version=p["version"], filename=r["name"],
                             url=r["url"], digest_algorithm="sha256", digest=r["sha256"],
                             bytes=r["bytes"], snapshot_sha1=r["sha1"], verification=r["status"],
                             retained=retained, retained_archive="debian"))
    require(len(rows) == 975 and len({r["snapshot_sha1"] for r in rows}) == 972, "Debian coverage mismatch")
    for r in json.load(member(old, "source-materials/source-index.json")):
        if r["component"].startswith("debian/"):
            continue
        r["retained_archive"] = "old"
        if r["retained"]:
            r["retained"] = "source-materials/" + r["retained"]
        rows.append(r)
    extra = json.load(member(stable, "materials/base-layer-review/alpine-inputs.json"))
    for p in extra["sources"]:
        require(p["status"] == "checksum_list_verified", "Incomplete Alpine base inputs")
        for r in p["files"]:
            require(r["status"] == "sha512_verified", "Unexpected Alpine verification")
            rows.append(dict(component="alpine/"+p["origin"], version=p["version"], filename=r["name"],
                             url=r["url"], digest_algorithm="sha512", digest=r["sha512"],
                             bytes=r["bytes"], verification=r["status"], retained=""))
    require(len(rows) == 1426 and len({(r["component"], r["version"], r["filename"]) for r in rows}) == 1426,
            "Unexpected source index coverage")
    require(sum(bool(r.get("retained")) for r in rows) == 311, "Unexpected retained coverage")
    return sorted(rows, key=lambda r: (r["component"], r["version"], r["filename"]))


def write_report(path, data):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as t:
        temp = Path(t.name)
        try:
            json.dump(data, t, indent=2)
            t.write("\n")
            t.flush()
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("release_dir", type=Path)
    p.add_argument("--retained-only", action="store_true")
    p.add_argument("--plan", action="store_true")
    p.add_argument("--max-mib", type=int, default=16384)
    a = p.parse_args()
    require(0 < a.max_mib <= 16384, "Invalid size budget")
    root = a.release_dir.resolve()
    require(root == Path("/mnt/Source/F-Droid-Updater/2.0.0"), "Unexpected release directory")
    mounts = subprocess.check_output(["findmnt","-rn","-T",str(root),"-o","SOURCE,FSTYPE"], text=True).splitlines()
    require(any(line.split() == ["192.168.13.10:/mnt/NVME/Source","nfs4"] for line in mounts),
            "Expected TrueNAS NFS mount not present")
    review, out = root/"review", root/"sources"
    require(out.is_dir() and not out.is_symlink() and out.resolve().is_relative_to(root), "Invalid sources directory")
    require(sha256(review/"source-materials-2.0.0-draft.tar.gz") == STABLE_SHA256, "Stable archive mismatch")
    require(sha256(review/"debian-verification-2.0.0.tar.gz") == "1edf6eb937836c04df078edf5b55e55e2cf7473dbe791a42b6d9585058897868",
            "Debian archive mismatch")
    with tarfile.open(review/"source-materials-2.0.0-draft.tar.gz", "r:gz") as stable, \
         tarfile.open(review/"debian-verification-2.0.0.tar.gz", "r:gz") as debian:
        nested = member(stable, "materials/source-materials-rc.3.4-review.tar.gz").read()
        require(hashlib.sha256(nested).hexdigest() == "34dd9e2d71a9708316278d60d45c1f9dc5eae7dd72b2e2853285b54c917a95a1", "Nested archive mismatch")
        with tarfile.open(fileobj=io.BytesIO(nested), mode="r:gz") as old:
            rows = index(stable, old, debian)
            print("Source index:", len(rows), "retained:", sum(bool(r.get("retained")) for r in rows), flush=True)
            if a.plan:
                return
            require(shutil.disk_usage(out).free >= (1024**3 if a.retained_only else a.max_mib*1024**2),
                    "Insufficient free space on TrueNAS")
            chosen = [r for r in rows if r.get("retained") or not a.retained_only]
            budget, results, consecutive = [a.max_mib*1024**2], [], 0
            archives = {"old": old, "debian": debian}
            stopped = None
            # Lock locally on web; reruns revalidate completed files.
            with open("/run/lock/fdroid-source-mirror-2.0.0.lock", "w") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                for i,row in enumerate(chosen, 1):
                    try:
                        if stopped:
                            result = "not_checked"
                        else:
                            result = retrieve(archives, row, out, budget, a.retained_only)
                            consecutive = 0
                    except (OSError, ValueError, HTTPException, tarfile.TarError, KeyError) as exc:
                        result = "FAILED: " + str(exc)[:500]
                        consecutive += 1
                        if isinstance(exc, HTTPError) and exc.code == 429:
                            stopped = "rate_limited"
                        elif consecutive >= 8 or budget[0] <= 0:
                            stopped = "failure_or_budget_limit"
                    results.append(dict(row, mirror_status=result))
                    if result != "not_checked":
                        print(f"{i}/{len(chosen)} {row['component']} {row['filename']} {result}", flush=True)
                count = sum(r["mirror_status"] in ("verified", "existing") for r in results)
                name = "retained-mirror-report.json" if a.retained_only else "source-mirror-report.json"
                write_report(out/name, dict(source_commit=REV, publication_approved=False,
                    retained_only=a.retained_only, total=len(chosen), verified=count,
                    complete=count == len(chosen), stopped=stopped, records=results))
                print(f"Mirror: {count}/{len(chosen)} verified; report: {out/name}", flush=True)
                if count != len(chosen):
                    sys.exit(1)


if __name__ == "__main__":
    main()
