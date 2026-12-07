"""Fail if Trivy loses the exact Debian source identity of runtime repacks."""
import json
import sys
from pathlib import Path

EXPECTED = {
    "apksigner": "android-platform-tools-apksig",
    "androguard": "androguard",
    "fdroidserver": "fdroidserver",
    "fdroid-updater-jarsigner": "openjdk-21",
    "openjdk-21-jre-headless": "openjdk-21",
}


def source_parts(version):
    epoch, sep, rest = version.partition(":")
    if not sep:
        epoch, rest = "0", epoch
    upstream, dash, revision = rest.rpartition("-")
    if not dash:
        upstream, revision = rest, ""
    return int(epoch), upstream, revision


def verify(report, inventory):
    packages = {}
    for result in report["Results"]:
        if result.get("Class") == "os-pkgs" and result.get("Type") == "debian":
            for pkg in result.get("Packages", []):
                packages.setdefault(pkg["Name"], []).append(pkg)
    rows = {}
    for line in inventory.splitlines():
        binary, source, version = line.split("\t")
        name = binary.split(":", 1)[0]
        if name in EXPECTED:
            if name in rows:
                raise ValueError(f"Duplicate package in inventory: {name}")
            rows[name] = (source, version)
    for name, expected_source in EXPECTED.items():
        source, version = rows[name]
        if source != expected_source or "+nyxor" in version:
            raise ValueError(f"Incorrect installed source identity: {name}")
        matches = packages.get(name, [])
        if len(matches) != 1:
            raise ValueError(f"Trivy did not report exactly one installed {name}")
        pkg = matches[0]
        actual = (pkg.get("SrcEpoch", 0), pkg.get("SrcVersion"), pkg.get("SrcRelease", ""))
        if pkg.get("SrcName") != source or actual != source_parts(version):
            raise ValueError(f"Trivy source identity mismatch: {name}: {actual!r}")
        print(f"TRIVY_SOURCE_OK {name} -> {source} {version}")


if __name__ == "__main__":
    verify(json.loads(Path(sys.argv[1]).read_text()), Path(sys.argv[2]).read_text())
