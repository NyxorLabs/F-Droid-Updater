#!/usr/bin/env python3
"""Stage selected exact corresponding-source downloads for the existing Stable draft.

Uses previously verified source identities; does not build, scan or publish images.
The selection is conservative evidence-based delivery, not a legal certification.
"""
import gzip
import hashlib
import io
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import time
from urllib.parse import quote

REV = "71d28f7459d967338d031c47e01bea6c703181a1"
MATERIALS_SHA = "abdc34cc5b5c845993b927ba69fc4f597b2d34483774e923a4409ab18bbcff7d"
REPORT_SHA = "ffb7a419f799b292248529a0a4eac0bb35aae879c677efaa51741f56f8623b16"
ALPINE = {
    ("alpine-baselayout", "3.7.2-r1"),
    ("apk-tools", "3.0.9-r0"),
    ("apk-tools", "3.0.11-r0"),
    ("busybox", "1.37.0-r31"),
    ("busybox", "1.37.0-r32"),
    ("pax-utils", "1.3.9-r1"),
}
NOTICE = Path(__file__).resolve().parents[1] / "docs/NOTICE-SUPPLEMENT-2.0.0.md"
SCOPE = NOTICE.with_name("release-debian-legacy-scope-2.0.0.txt")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path, algorithm="sha256"):
    with path.open("rb") as f:
        return hashlib.file_digest(f, algorithm).hexdigest()


def segment(value):
    require(isinstance(value, str) and value not in (".", "..") and
            re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.+~:@-]*", value) is not None,
            f"Unsafe file name: {value!r}")
    return value


def member(archive, name):
    m = archive.getmember(name)
    require(m.isfile() and m.size <= 64 * 1024**2, f"Unexpected member {name}")
    return archive.extractfile(m).read()


def put(data, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    require(not target.exists(), f"Duplicate target {target}")
    target.write_bytes(data)


def verify(path, algorithm, expected, size):
    require(path.is_file() and path.stat().st_size == size and
            digest(path, algorithm) == expected, f"Source mismatch: {path.name}")


def fetch(urls, target, algorithm, expected, size, cache):
    require(0 < size <= 512 * 1024**2, "Unexpected source size")
    require(re.fullmatch(r"[a-f0-9]+", expected) is not None and
            len(expected) == hashlib.new(algorithm).digest_size * 2, "Bad digest")
    saved = cache / (algorithm + "-" + expected)
    if not saved.exists():
        errors = []
        for url in dict.fromkeys(urls):
            require(url.startswith("https://"), "HTTPS source required")
            partial = saved.with_suffix(".partial")
            try:
                time.sleep(0.75)
                subprocess.run([
                    "curl", "--fail", "--silent", "--show-error", "--location",
                    "--proto", "=https", "--proto-redir", "=https",
                    "--retry", "2", "--retry-delay", "2", "--max-time", "180",
                    "--max-filesize", str(size), "-o", str(partial), url,
                ], check=True, timeout=600)
                verify(partial, algorithm, expected, size)
                partial.rename(saved)
                break
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                errors.append(str(exc))
            finally:
                partial.unlink(missing_ok=True)
        else:
            raise RuntimeError(f"Unable to obtain {target.name}: {errors}")
    verify(saved, algorithm, expected, size)
    target.parent.mkdir(parents=True, exist_ok=True)
    require(not target.exists(), f"Duplicate target {target}")
    shutil.copyfile(saved, target)


def stage_debian(report, dsc_dir, dest, cache):
    keys = {tuple(line.split()) for line in SCOPE.read_text().splitlines()
            if line.strip() and not line.startswith("#")}
    require(len(keys) == 52 and all(len(k) == 2 for k in keys), "Unexpected Debian selection")
    packages = [p for p in report["packages"] if (p["package"], p["version"]) in keys]
    require(len(packages) == len(keys), "Incomplete selected source identities")
    for p in packages:
        require(p["status"] == "complete_file_hashes_verified", "Unverified Debian version")
        directory = dest / segment(p["package"]) / segment(p["version"])
        for f in p["files"]:
            name = segment(f["name"])
            path = directory / name
            identity = f["sha1"]
            require(re.fullmatch(r"[a-f0-9]{40}", identity) is not None, "Invalid Snapshot identity")
            if name.endswith(".dsc"):
                saved = dsc_dir / (identity + ".dsc")
                verify(saved, "sha256", f["sha256"], f["bytes"])
                put(saved.read_bytes(), path)
            else:
                fetch([f["url"], "https://snapshot.debian.org/file/" + identity],
                      path, "sha256", f["sha256"], f["bytes"], cache)
            require(digest(path, "sha1") == identity, f"Snapshot identity mismatch: {name}")
        print("Debian source staged:", p["package"], p["version"], flush=True)
    put(SCOPE.read_bytes(), dest / "SELECTED-VERSIONS.txt")
    return packages


def recipe_tree(commit, api_path, target):
    """Preserve all regular files in the exact aports recipe directory."""
    data = json.loads(subprocess.check_output([
        "gh", "api", "repos/alpinelinux/aports/contents/" +
        quote(api_path, safe="/") + "?ref=" + commit,
    ], timeout=90))
    require(isinstance(data, list) and len(data) < 1000, "Invalid recipe directory")
    for item in data:
        name = segment(item["name"])
        path = target / name
        require(item["path"] == api_path + "/" + name, "Recipe path mismatch")
        if item["type"] == "dir":
            recipe_tree(commit, item["path"], path)
            continue
        require(item["type"] == "file" and 0 <= item["size"] <= 4 * 1024**2,
                "Unexpected aports recipe entry")
        url = "https://raw.githubusercontent.com/alpinelinux/aports/" + commit + "/" + quote(item["path"], safe="/")
        raw = subprocess.check_output([
            "curl", "--fail", "--silent", "--show-error", "--location",
            "--proto", "=https", "--proto-redir", "=https", "--retry", "2",
            "--max-time", "60", "--max-filesize", str(4 * 1024**2), url,
        ], timeout=180)
        blob = hashlib.sha1(f"blob {len(raw)}\0".encode() + raw).hexdigest()
        require(len(raw) == item["size"] and blob == item["sha"], "Recipe blob mismatch")
        put(raw, path)


def stage_alpine(stable, prior, dest, cache):
    old_rows = json.loads(member(prior, "source-materials/reports/alpine-inputs.json"))
    base_rows = json.loads(member(stable, "materials/base-layer-review/alpine-inputs.json"))["sources"]
    rows = [(p, prior, "source-materials/recipes") for p in old_rows]
    rows += [(p, stable, "materials/base-layer-review/alpine-recipes") for p in base_rows]
    chosen = [(p, archive, prefix) for p, archive, prefix in rows
              if (p["origin"], p["version"]) in ALPINE]
    require(len(chosen) == len(ALPINE) and
            {(p["origin"], p["version"]) for p, _, _ in chosen} == ALPINE,
            "Incomplete selected Alpine sources")
    for p, archive, prefix in chosen:
        origin, version, commit = p["origin"], p["version"], p["commit"]
        require(re.fullmatch(r"[a-f0-9]{40}", commit) is not None, "Invalid aports commit")
        directory = dest / segment(origin) / segment(version)
        expected_recipe = member(archive, f"{prefix}/{origin}-{commit}.APKBUILD")
        recipe_tree(commit, "main/" + origin, directory / "aports")
        require((directory / "aports/APKBUILD").read_bytes() == expected_recipe,
                "Pinned recipe differs from retained recipe")
        for f in p["files"]:
            require(f["status"] == "sha512_verified", "Unverified Alpine source")
            name = segment(f["name"])
            target = directory / "distfiles" / name
            recipe_file = directory / "aports" / name
            if (recipe_file.is_file() and recipe_file.stat().st_size == f["bytes"]
                    and digest(recipe_file, "sha512") == f["sha512"]):
                put(recipe_file.read_bytes(), target)
            else:
                fetch([f["url"]], target, "sha512", f["sha512"], f["bytes"], cache)
        print("Alpine source staged:", origin, version, flush=True)
    return [p for p, _, _ in chosen]


def pack(root, output):
    files = sorted(p for p in root.rglob("*") if p.is_file())
    put("".join(f"{digest(p)}  {p.relative_to(root).as_posix()}\n"
                for p in files).encode(), root / "SHA256SUMS")
    with output.open("xb") as target, gzip.GzipFile(
            filename="", fileobj=target, mode="wb", compresslevel=1, mtime=0) as compressed:
        with tarfile.open(fileobj=compressed, mode="w|") as archive:
            for path in sorted(p for p in root.rglob("*") if p.is_file()):
                info = tarfile.TarInfo(root.name + "/" + path.relative_to(root).as_posix())
                info.size = path.stat().st_size
                info.mode = 0o644
                with path.open("rb") as source:
                    archive.addfile(info, source)


def main():
    materials, verification, work, assets = map(Path, sys.argv[1:])
    require(digest(materials) == MATERIALS_SHA, "Unexpected stable materials")
    report_file = verification / "report.json"
    require(digest(report_file) == REPORT_SHA, "Unexpected verification report")
    report = json.loads(report_file.read_bytes())
    require(report["source_commit"] == REV and report["verified_packages"] == 302 and
            report["unique_verified_files"] == 972 and report["all_file_hashes_verified"] is True,
            "Unexpected review identity")
    work.mkdir(exist_ok=False)
    assets.mkdir(exist_ok=False)
    cache = work / "cache"
    cache.mkdir()
    with tarfile.open(materials) as stable:
        stable_manifest = member(stable, "materials/stable-manifest.json")
        require(hashlib.sha256(stable_manifest).hexdigest() == report["stable_manifest_sha256"],
                "Review manifest binding mismatch")
        with tarfile.open(fileobj=io.BytesIO(member(stable, "materials/source-materials-rc.3.4-review.tar.gz"))) as prior:
            debian = work / "debian-legacy-source-2.0.0"
            alpine = work / "alpine-legacy-source-2.0.0"
            notices = work / "notice-supplement-2.0.0"
            d = stage_debian(report, verification / "dsc", debian, cache)
            a = stage_alpine(stable, prior, alpine, cache)
            put(NOTICE.read_bytes(), notices / "NOTICE-SUPPLEMENT-2.0.0.md")
            with tarfile.open(fileobj=io.BytesIO(member(stable,
                    "materials/stable-evidence/runtime/debian-notices.tar.gz"))) as n:
                put(member(n, "common-licenses/MPL-2.0"), notices / "MPL-2.0.txt")
            put(json.dumps({"source_commit": REV, "packages": d}, indent=2).encode(), debian / "source-records.json")
            put(json.dumps({"source_commit": REV, "packages": a}, indent=2).encode(), alpine / "source-records.json")
            for root in (debian, alpine, notices):
                put(("F-Droid Updater 2.0.0 — selected source delivery material\n"
                     "Exact tested revision: " + REV + "\n"
                     "This is a targeted delivery supplement to the existing full source index and notices; "
                     "not an exhaustive license clearance. See SOURCE-ACCESS-2.0.0.md and original review assets.\n").encode(),
                    root / "README.txt")
                pack(root, assets / (root.name + ".tar.gz"))
    put("".join(f"{digest(p)}  {p.name}\n" for p in sorted(assets.iterdir())).encode(),
        assets / "SOURCE-DELIVERY-SHA256SUMS")
    print("Selected source packages staged: 52 Debian and 6 Alpine versions. No publication approval.", flush=True)


if __name__ == "__main__":
    main()
