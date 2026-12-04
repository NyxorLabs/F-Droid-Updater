"""Collect exact Debian source packages from the tested image, without rebuilding it."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import time
from urllib.parse import quote
from urllib.request import Request, urlopen

BASE = "https://snapshot.debian.org"
LIMIT = 900 * 1024**2


def request(url, target=None, expected=None):
    for attempt in range(3):
        try:
            with urlopen(Request(url, headers={"User-Agent": "NyxorLabs-F-Droid-Updater/source-release"}), timeout=90) as response:
                if target is None:
                    return json.loads(response.read(4 * 1024**2))
                digest = hashlib.sha1()
                with target.open("wb") as handle:
                    while chunk := response.read(1024**2):
                        digest.update(chunk)
                        handle.write(chunk)
                if digest.hexdigest() != expected:
                    raise RuntimeError("Snapshot file checksum mismatch")
                return
        except Exception:
            if target:
                target.unlink(missing_ok=True)
            if attempt == 2:
                raise
            time.sleep(3 * (attempt + 1))


def archived_source(package, version, destination):
    url = BASE + "/mr/package/" + quote(package, safe="") + "/" + quote(version, safe="") + "/srcfiles?fileinfo=1"
    metadata = request(url)
    hashes = [item["hash"] for item in metadata["result"]]
    if not hashes or not all(re.fullmatch(r"[a-f0-9]{40}", h) for h in hashes):
        raise RuntimeError("Invalid snapshot source listing")
    for h in hashes:
        names = {item["name"] for item in metadata["fileinfo"][h]}
        if len(names) != 1:
            raise RuntimeError("Ambiguous snapshot filename")
        name, = names
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9+_.~:-]*", name):
            raise RuntimeError("Unsafe snapshot filename")
        target = destination / name
        if target.exists():
            raise RuntimeError("Duplicate snapshot filename")
        request(BASE + "/file/" + h, target, h)


def verify_source(package, version, destination):
    dsc, = destination.glob("*.dsc")
    raw = dsc.read_text(encoding="utf-8")
    fields = dict(re.findall(r"^(Source|Version): (.+)$", raw, re.M))
    if fields != {"Source": package, "Version": version}:
        raise RuntimeError("Source package identity mismatch")
    block = re.search(r"^Checksums-Sha256:\n((?: [^\n]+\n)+)", raw, re.M)
    if not block:
        raise RuntimeError("Source package lacks SHA256 file checksums")
    approved = {dsc.name}
    for line in block[1].splitlines():
        digest, size, name = line.split()
        if not re.fullmatch(r"[a-f0-9]{64}", digest) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9+_.~:-]*", name):
            raise RuntimeError("Malformed source checksum")
        path = destination / name
        with path.open("rb") as handle:
            actual = hashlib.file_digest(handle, "sha256").hexdigest()
        if actual != digest or path.stat().st_size != int(size):
            raise RuntimeError("Source package file differs from DSC")
        approved.add(name)
    if approved != {p.name for p in destination.iterdir()}:
        raise RuntimeError("Unexpected source package files")


def main():
    out = Path(sys.argv[1]).resolve()
    out.mkdir(exist_ok=True)
    source = out / "packages"
    source.mkdir()
    manifest = subprocess.check_output(
        ["dpkg-query", "-W", "-f=${binary:Package}\t${Version}\t${source:Package}\t${source:Version}\n"],
        text=True)
    (out / "installed-packages.tsv").write_text(manifest)
    pairs = sorted({tuple(line.split("\t")[2:]) for line in manifest.splitlines()})
    if not pairs or any(len(pair) != 2 or not re.fullmatch(r"[a-z0-9][a-z0-9+.-]*", pair[0])
                        or not re.fullmatch(r"[A-Za-z0-9+.:~\-]+", pair[1]) for pair in pairs):
        raise RuntimeError("Incomplete installed source inventory")
    # Use signed apt indexes first; archived versions fall back to Debian Snapshot.
    for path in Path("/etc/apt/sources.list.d").glob("*.sources"):
        path.write_text(re.sub(r"^Types: deb$", "Types: deb deb-src", path.read_text(), flags=re.M))
    subprocess.run(["apt-get", "-o", "Acquire::Retries=3", "update"], check=True)
    for index, (package, version) in enumerate(pairs, 1):
        print(f"[{index}/{len(pairs)}] {package}={version}", flush=True)
        destination = source / package / version.replace(":", "_")
        destination.mkdir(parents=True)
        result = subprocess.run(["apt-get", "-o", "Acquire::Retries=3", "source",
                                 "--download-only", "--only-source", package + "=" + version],
                                cwd=destination, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if result.returncode:
            shutil.rmtree(destination)
            destination.mkdir()
            archived_source(package, version, destination)
        verify_source(package, version, destination)
    # Keep package sets together where possible, below GitHub's 2 GiB asset cap.
    # Archive members are already compressed upstream tarballs; avoid recompression.
    files = sorted(source.rglob("*"))
    archive = None
    size = 0
    count = 0
    try:
        for path in files:
            if not path.is_file():
                continue
            length = path.stat().st_size + 4096
            if length >= 2 * 1024**3 - 1024**2:
                raise RuntimeError("Source file exceeds release asset limit")
            if archive is None or size + length > LIMIT:
                if archive:
                    archive.close()
                count += 1
                archive = tarfile.open(out / f"debian-sources-{count:02d}.tar", "w")
                archive.add(out / "installed-packages.tsv", arcname="installed-packages.tsv")
                size = (out / "installed-packages.tsv").stat().st_size + 4096
            archive.add(path, arcname=str(path.relative_to(out)))
            size += length
    finally:
        if archive:
            archive.close()
    shutil.rmtree(source)
    if not count:
        raise RuntimeError("No source archives generated")
    print(f"Prepared {count} source archives", flush=True)


if __name__ == "__main__":
    main()
