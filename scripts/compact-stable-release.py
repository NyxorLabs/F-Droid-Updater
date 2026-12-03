#!/usr/bin/env python3
"""Consolidate the already published 2.0.0 source assets without losing bytes."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile

REPO = "NyxorLabs/F-Droid-Updater"
RELEASE = f"repos/{REPO}/releases/467834017"
TAG = "v2.0.0"
REV = "71d28f7459d967338d031c47e01bea6c703181a1"
BUNDLE = "third-party-sources-2.0.0.tar.gz"
RECEIPT = "image-digests-2.0.0.json"
ORIGINALS = {
    "alpine-legacy-source-2.0.0.tar.gz": "83b9a90028a7750cd78946123fbebc1889e6148ee4b17e3ccd4518f3f0fe2cd8",
    "debian-legacy-source-2.0.0.tar.gz": "fc70f668635f94955bc3138ced0abb4ad83a2137ea7610c632ba5a4f2bbf9ee2",
    "debian-verification-2.0.0.tar.gz": "1edf6eb937836c04df078edf5b55e55e2cf7473dbe791a42b6d9585058897868",
    "MANUAL-NOTICE-REVIEW-2.0.0.md": "95ca01731a365d3d1b54c6f26ac8af5b7914e9c14f6d1a69174e5f998a3820af",
    "notice-supplement-2.0.0.tar.gz": "1b646f4c9dd970acab9765f99c8803dffa465ee128870b6f0c91b35a7c45375c",
    "project-source-2.0.0.tar.gz": "c29b65c54aade131a89a1750513b9f65edf525940288b1a22da597fa4c105835",
    "PROVENANCE-SHA256SUMS": "2d93b16dad1c402cfb3ec18950660f8b7f19384f5d7b4c19d5b0e44f6c41b943",
    "release-provenance-supplement-2.0.0.tar.gz": "07994a40c5849278e4895b7510db79c63f9c36518533301dfbc452208d77dbe2",
    "RELEASE-REVIEW-2.0.0.md": "18e0883fbb5a80c5ea57b4350a5d0fc8d421600eccbc31b704add3018a09ffb2",
    "SHA256SUMS": "595ab828cf873b79cfd5e6fa7fb5ba7bd95840785278c7840a4de4a62412973a",
    "SOURCE-ACCESS-2.0.0.md": "b84122d415231e2f74720103db739c051e9f9389d96c1716ad41a21dea097669",
    "SOURCE-DELIVERY-SHA256SUMS": "0e6c5cb03a8be572180806033a3d6ec189b5ec74453ec22b3471dba400e01dd7",
    "source-materials-2.0.0-draft.tar.gz": "abdc34cc5b5c845993b927ba69fc4f597b2d34483774e923a4409ab18bbcff7d",
}


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def gh(*args):
    return subprocess.check_output(["gh", *args], text=True)


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def release():
    data = json.loads(gh("api", RELEASE))
    require(data["id"] == 467834017 and data["tag_name"] == TAG
            and not data["draft"] and data["target_commitish"] == REV,
            "Unexpected release")
    assets = {a["name"]: a for a in data["assets"]}
    require(len(assets) == len(data["assets"]), "Duplicate asset names")
    return data, assets


def download(name, target):
    url = f"https://github.com/{REPO}/releases/download/{TAG}/{name}"
    subprocess.run(["curl", "--fail", "--silent", "--show-error", "--location",
                    "--proto", "=https", "--proto-redir", "=https",
                    "--retry", "3", "--max-time", "600", "-o", str(target), url], check=True)


def verify_bundle(path, expected):
    found = set()
    with tarfile.open(path, "r|gz") as archive:
        for m in archive:
            require(m.isfile() and m.name in expected and m.name not in found,
                    f"Unexpected archive member: {m.name}")
            with archive.extractfile(m) as f:
                require(hashlib.file_digest(f, "sha256").hexdigest() == expected[m.name],
                        f"Archive member differs: {m.name}")
            found.add(m.name)
    require(found == set(expected), "Incomplete source bundle")


def main():
    receipt, notes = map(Path, sys.argv[1:])
    expected = dict(ORIGINALS)
    expected[RECEIPT] = sha(receipt)
    _, assets = release()
    require(set(assets) <= set(expected) | {BUNDLE}, "Unrecognized asset: refusing cleanup")
    for name in set(assets) & set(expected):
        require(assets[name]["digest"] == "sha256:" + expected[name],
                f"Existing asset differs: {name}")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        bundle = root / BUNDLE
        if BUNDLE not in assets:
            require(set(ORIGINALS) <= set(assets), "Missing original source assets")
            for name, digest in ORIGINALS.items():
                target = root / name
                download(name, target)
                require(sha(target) == digest, f"Original asset differs: {name}")
                print("Preserved", name, flush=True)
            with tarfile.open(bundle, "x:gz", compresslevel=1) as archive:
                for name in sorted(ORIGINALS):
                    archive.add(root / name, arcname=name, recursive=False)
                archive.add(receipt, arcname=RECEIPT, recursive=False)
            verify_bundle(bundle, expected)
            digest = sha(bundle)
            gh("release", "upload", TAG, str(bundle), "--repo", REPO)
        else:
            digest = assets[BUNDLE]["digest"].removeprefix("sha256:")
        # Verify the replacement is anonymously downloadable before removing
        # any individual attachment. A failed transfer leaves originals intact.
        _, assets = release()
        require(assets[BUNDLE]["digest"] == "sha256:" + digest,
                "Uploaded bundle digest mismatch")
        public_copy = root / "public-copy.tar.gz"
        download(BUNDLE, public_copy)
        require(sha(public_copy) == digest, "Public bundle digest mismatch")
        verify_bundle(public_copy, expected)
        gh("release", "edit", TAG, "--repo", REPO, "--notes-file", str(notes),
           "--latest=false")
        data, assets = release()
        require(data["body"].strip() == notes.read_text().strip(),
                "Release notes were not updated")
        # Only known, byte-identical assets are eligible for removal.
        for name in sorted(set(assets) & set(expected)):
            _, current = release()
            require(current[BUNDLE]["digest"] == "sha256:" + digest,
                    "Replacement bundle changed")
            if name not in current:
                continue
            asset = current[name]
            require(asset["digest"] == "sha256:" + expected[name],
                    f"Refusing to delete changed asset: {name}")
            gh("api", "-X", "DELETE", f"repos/{REPO}/releases/assets/{asset['id']}")
            print("Consolidated", name, flush=True)
        _, final = release()
        require(set(final) == {BUNDLE}, "Unexpected remaining release assets")
        require(final[BUNDLE]["digest"] == "sha256:" + digest, "Final digest mismatch")
        print(f"PUBLIC SOURCE BUNDLE VERIFIED: {BUNDLE} sha256:{digest}", flush=True)


if __name__ == "__main__":
    main()
