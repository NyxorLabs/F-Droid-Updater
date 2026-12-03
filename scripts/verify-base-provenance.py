#!/usr/bin/env python3
"""Check exact amd64 base image layer identities against registry manifests.
No image pulls, builds, or publication; metadata requests only.
"""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import urlencode

DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
ACCEPT = ", ".join(("application/vnd.oci.image.index.v1+json",
                    "application/vnd.docker.distribution.manifest.list.v2+json",
                    "application/vnd.oci.image.manifest.v1+json",
                    "application/vnd.docker.distribution.manifest.v2+json"))
BASES = {
    "updater": ("debian", "8aa5a7bf5a1955bddbe7d74fcdd0b91ab30e74362a8b73af672b0481b35b44a0",
                "ab3b3c8c5159eebfca4376430132d53c4d425f869c765ecbe47177a030da575d", "debian-base.json"),
    "web": ("nginx", "8eb04fe3b385090e9aa02961f77398ad09b6bf33ab07f6669a5bb7acce22c0d3",
            "0616b208d25086f7a903e993626c56193787307fec4423bf7d3ce77194d2b1c5", "nginx-base.json"),
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def curl(url, *headers):
    # curl does not forward Authorization on cross-host redirects by default.
    argv = ["curl", "--fail", "--silent", "--show-error", "--location", "--proto", "=https",
            "--proto-redir", "=https", "--max-time", "90", "--retry", "2",
            "--max-filesize", "4194304"]
    for header in headers:
        argv.extend(("-H", header))
    return subprocess.check_output(argv + [url], timeout=300)


def verify_digest(raw, digest):
    require(DIGEST.fullmatch(digest) is not None, "Invalid digest")
    require("sha256:" + hashlib.sha256(raw).hexdigest() == digest,
            "Registry returned bytes that do not match " + digest)


def check(role, base, stable, out, inv):
    name, index_hex, manifest_hex, record_file = base
    index_digest, manifest_digest = "sha256:" + index_hex, "sha256:" + manifest_hex
    root = out / name
    root.mkdir()
    repo = "library/" + name
    token = json.loads(curl("https://auth.docker.io/token?" + urlencode(
        {"service": "registry.docker.io", "scope": "repository:" + repo + ":pull"})))["token"]
    auth = "Authorization: Bearer " + token
    registry = "https://registry-1.docker.io/v2/" + repo
    index = curl(registry + "/manifests/" + index_digest, auth, "Accept: " + ACCEPT)
    verify_digest(index, index_digest)
    (root / "index.json").write_bytes(index)
    matches = [m for m in json.loads(index)["manifests"]
               if m.get("platform", {}).get("os") == "linux"
               and m["platform"].get("architecture") == "amd64"]
    require(len(matches) == 1 and matches[0]["digest"] == manifest_digest,
            "Unexpected platform manifest")
    manifest = curl(registry + "/manifests/" + manifest_digest, auth, "Accept: " + ACCEPT)
    verify_digest(manifest, manifest_digest)
    (root / "manifest.json").write_bytes(manifest)
    body = json.loads(manifest)
    config_digest = body["config"]["digest"]
    require(DIGEST.fullmatch(config_digest) is not None, "Invalid config digest")
    config = curl(registry + "/blobs/" + config_digest, auth)
    verify_digest(config, config_digest)
    require(len(config) == body["config"]["size"], "Configuration size mismatch")
    (root / "config.json").write_bytes(config)
    cfg = json.loads(config)
    require(cfg["architecture"] == "amd64" and cfg["os"] == "linux", "Unexpected config platform")
    diffs = cfg["rootfs"]["diff_ids"]
    recorded, = json.loads((stable / record_file).read_text())
    require(recorded["RepoDigests"] == [name + "@" + index_digest], "Audit base reference mismatch")
    require(diffs == recorded["RootFS"]["Layers"], "Registry base and saved base layers differ")
    require(diffs == inv["images"][role]["layers"][:len(diffs)], "Stable image base prefix differs")
    require(len(diffs) == len(body["layers"]), "Layer count differs")
    report = {"repository": repo, "index_digest": index_digest, "amd64_manifest_digest": manifest_digest,
              "amd64_config_digest": config_digest, "recorded_base_id": recorded["Id"],
              "recorded_base_id_matches_config": recorded["Id"] == config_digest,
              "base_diff_ids": diffs, "stable_image_id": inv["images"][role]["id"],
              "stable_layer_prefix_matches": True}
    print(name, "verified layer prefix", len(diffs), "config", config_digest, flush=True)
    return report


def main(stable, out):
    out.mkdir(exist_ok=False)
    inv = json.loads((stable / "runtime/inventory.json").read_text())
    require((stable / "source-commit.txt").read_text().strip() ==
            "71d28f7459d967338d031c47e01bea6c703181a1", "Unexpected stable revision")
    report = {"publication_approved": False, "source_commit": "71d28f7459d967338d031c47e01bea6c703181a1",
              "bases": {role: check(role, base, stable, out, inv) for role, base in BASES.items()},
              "limitations": ["Layer identity is not proof of complete original build inputs or license scope.",
                              "The saved base Id fields may contain index digests; config digests above are authoritative for platform image identity."]}
    (out / "report.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main(*(Path(p) for p in sys.argv[1:]))
