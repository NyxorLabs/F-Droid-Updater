#!/usr/bin/env python3
"""Fetch one reviewed source component (or retained sources offline). No extraction/execution."""
import argparse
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

ARCHIVE_SHA256 = "17c305208debe9e603d5b252c5e06794c12c0b2fc896dbbbe387be59147f42a2"
ROOT = "fdroid-source-review-2.0.0/"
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
    path.parent.mkdir(parents=True, exist_ok=True)
    require(path.parent.resolve().is_relative_to(out.resolve()) and not path.is_symlink(), "Unsafe destination")
    if path.exists():
        with path.open("rb") as stream:
            require(hashlib.file_digest(stream, algo).hexdigest() == row["digest"], "Existing file differs")
        return "existing"
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        temp = Path(tmp.name)
        try:
            if row.get("retained"):
                with member(tar, ROOT + row["retained"]) as raw:
                    if row.get("retained_member"):
                        with tarfile.open(fileobj=io.BytesIO(raw.read()), mode="r:*") as nested:
                            with member(nested, row["retained_member"]) as src:
                                checked_copy(src, tmp, row, budget)
                    else:
                        checked_copy(raw, tmp, row, budget)
            else:
                require(not offline, "No retained copy")
                urls = [row["url"]]
                if row.get("snapshot_sha1"):
                    identity = row["snapshot_sha1"]
                    require(re.fullmatch(r"[a-f0-9]{40}", identity), "Invalid Snapshot identity")
                    urls.append("https://snapshot.debian.org/file/" + identity)
                errors = []
                for url in dict.fromkeys(urls):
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
                    except (OSError, ValueError) as exc:
                        errors.append(str(exc))
                        tmp.seek(0)
                        tmp.truncate()
                else:
                    raise ValueError("; ".join(errors))
            tmp.flush()
            require(not path.exists(), "Output already exists")
            temp.rename(path)
        finally:
            temp.unlink(missing_ok=True)
    return "verified"


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("archive", type=Path)
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--component", help="Exact component, e.g. debian/fdroidserver")
    group.add_argument("--retained", action="store_true", help="Only files stored inside the reviewed archive")
    group.add_argument("--list", action="store_true", help="List available components")
    p.add_argument("--version", help="Restrict to an exact version")
    p.add_argument("--output", type=Path)
    p.add_argument("--offline", action="store_true")
    p.add_argument("--max-mib", type=int, default=2048)
    a = p.parse_args()
    require(0 < a.max_mib <= 16384, "Invalid size budget")
    require(sha256(a.archive) == ARCHIVE_SHA256, "Unexpected review archive SHA256")
    with tarfile.open(a.archive, "r:gz") as tar:
        with member(tar, ROOT + "source-index.json") as index:
            rows = json.load(index)
        require(len(rows) == 1426, "Unexpected source index size")
        if a.list:
            for component, version in sorted({(r["component"], r["version"]) for r in rows}):
                print(component, version, sep="\t")
            return
        require(a.output is not None, "--output is required")
        chosen = [r for r in rows if (r.get("retained") if a.retained else r["component"] == a.component)
                  and (not a.version or r["version"] == a.version)]
        require(chosen, "No matching source records")
        a.output.mkdir(parents=True, exist_ok=True)
        budget = [a.max_mib * 1024**2]
        failures = 0
        for row in chosen:
            try:
                result = retrieve(tar, row, a.output, budget, a.offline or a.retained)
            except (OSError, ValueError, tarfile.TarError) as exc:
                failures += 1
                result = "FAILED: " + str(exc)
            print(row["component"], row["filename"], result, flush=True)
        print(f"Records: {len(chosen)}, failures: {failures}")
        if failures:
            sys.exit(1)


if __name__ == "__main__":
    main()
