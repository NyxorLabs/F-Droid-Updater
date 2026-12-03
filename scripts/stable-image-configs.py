#!/usr/bin/env python3
"""Read the actual configuration digests in a trusted Docker save archive.

The recorded Docker image ID can be store-specific. Compare raw config bytes,
platform, labels and rootfs identities instead of treating an ID as a registry
manifest digest. No image is rebuilt or executed.
"""
import hashlib
import json
import re
import sys
import tarfile

REV = "71d28f7459d967338d031c47e01bea6c703181a1"
TAGS = {"fdroid-updater:ci", "fdroid-web:ci"}
HEX = re.compile(r"sha256:[0-9a-f]{64}")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read_configs(stream):
    configs = {}
    manifest = None
    with tarfile.open(fileobj=stream, mode="r|*") as archive:
        for item in archive:
            if not item.isfile() or item.size > 4 * 1024**2:
                continue
            name = item.name.removeprefix("./")
            if not (name.endswith(".json") or name.startswith("blobs/sha256/")):
                continue
            raw = archive.extractfile(item).read()
            try:
                data = json.loads(raw)
            except (ValueError, UnicodeError):
                continue
            if name == "manifest.json":
                require(manifest is None, "Duplicate Docker manifest")
                manifest = data
            elif isinstance(data, dict) and "rootfs" in data and "config" in data:
                require(name not in configs, "Duplicate image configuration")
                digest = "sha256:" + hashlib.sha256(raw).hexdigest()
                if name.startswith("blobs/sha256/"):
                    require(name == "blobs/sha256/" + digest[7:],
                            "Configuration blob name does not match bytes")
                configs[name] = (digest, data)

    require(isinstance(manifest, list), "Docker manifest.json not found")
    result = {}
    for entry in manifest:
        for ref in entry.get("RepoTags") or []:
            tag = ref.rsplit("/", 1)[-1]
            require(tag in TAGS and tag not in result, "Unexpected or duplicate image tag")
            digest, cfg = configs[entry["Config"].removeprefix("./")]
            require(cfg["os"] == "linux" and cfg["architecture"] == "amd64",
                    "Unexpected platform")
            labels = cfg["config"]["Labels"]
            require(labels.get("org.opencontainers.image.revision") == REV,
                    "Unexpected source revision")
            require(labels.get("org.opencontainers.image.version") == "2.0.0",
                    "Unexpected image version")
            layers = cfg["rootfs"]["diff_ids"]
            require(layers and all(HEX.fullmatch(d) for d in layers),
                    "Invalid layer identities")
            require(len(entry["Layers"]) == len(layers), "Layer count differs")
            result[tag] = {"config_digest": digest, "diff_ids": layers,
                           "platform": "linux/amd64", "revision": REV}
    require(set(result) == TAGS, "Archive must contain both tested images")
    return result


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: stable-image-configs.py ARCHIVE|-")
    if sys.argv[1] == "-":
        result = read_configs(sys.stdin.buffer)
    else:
        with open(sys.argv[1], "rb") as stream:
            result = read_configs(stream)
    print(json.dumps(result, indent=2, sort_keys=True))
