"""Generate review evidence, not a declaration of compliance."""
import csv
import hashlib
import json
from pathlib import Path
import re
import posixpath
import sys
import tarfile
from urllib.parse import quote


def alpine_packages(raw):
    packages = []
    for block in raw.split("\n\n"):
        fields = {}
        for line in block.splitlines():
            if len(line) > 2 and line[1] == ":":
                fields.setdefault(line[0], line[2:])
        if "P" in fields:
            packages.append({name: fields.get(key, "") for key, name in
                             (("P", "package"), ("V", "version"), ("o", "origin"),
                              ("L", "license"), ("c", "commit"), ("A", "architecture"))})
    if not packages or any(not p["version"] for p in packages):
        raise ValueError("Invalid or empty Alpine inventory")
    return sorted(packages, key=lambda p: p["package"])


def debian_packages(raw):
    packages = []
    for row in csv.reader(raw.splitlines(), delimiter="\t"):
        if len(row) != 6 or not all(row[:5]):
            raise ValueError("Incomplete Debian package record")
        packages.append(dict(zip(("package", "version", "source", "source_version",
                                  "architecture", "installed_kib"), row)))
    if not packages:
        raise ValueError("Empty Debian inventory")
    return packages


def source_candidates(debian, alpine):
    sources = []
    for package, version in sorted({(p["source"], p["source_version"]) for p in debian}):
        api = "https://snapshot.debian.org/mr/package/{}/{}/srcfiles".format(
            quote(package, safe=""), quote(version, safe=""))
        sources.append({"distribution": "debian", "package": package, "version": version,
                        "lookup": api, "status": "unverified"})
    for origin, commit, version in sorted({(p["origin"] or p["package"], p["commit"],
                                          p["version"]) for p in alpine}):
        valid = bool(re.fullmatch(r"[a-f0-9]{40}", commit))
        sources.append({"distribution": "alpine", "origin": origin, "version": version,
                        "commit": commit, "status": "unverified" if valid else "missing_build_commit",
                        "lookup": ("https://gitlab.alpinelinux.org/alpine/aports/-/tree/" + commit
                                   if valid else None)})
    return sources


def notice_exists(members, path):
    """Resolve archive-local symlinks, including symlinked parent directories."""
    seen = set()
    for _ in range(32):
        if path in seen or path.startswith("/") or path == ".." or path.startswith("../"):
            return False
        seen.add(path)
        parts = path.split("/")
        changed = False
        for i in range(1, len(parts) + 1):
            prefix = "/".join(parts[:i])
            member = members.get(prefix)
            if member and (member.issym() or member.islnk()):
                target = member.linkname
                if target.startswith("/usr/share/"):
                    target = target[len("/usr/share/"):]
                elif target.startswith("/"):
                    return False
                elif member.issym():
                    target = posixpath.join(posixpath.dirname(prefix), target)
                path = posixpath.normpath(posixpath.join(target, *parts[i:]))
                changed = True
                break
        if not changed:
            member = members.get(path)
            return bool(member and member.isfile())
    return False


def main():
    root = Path(sys.argv[1])
    debian = debian_packages((root / "debian-packages.tsv").read_text())
    alpine = alpine_packages((root / "alpine-installed.txt").read_text())
    # Inspect member names only, never extract untrusted archive paths.
    with tarfile.open(root / "debian-notices.tar.gz") as archive:
        members = {posixpath.normpath(m.name): m for m in archive.getmembers()}
    missing = [p["package"] for p in debian
               if not notice_exists(members, "doc/" + p["package"] + "/copyright")]
    with tarfile.open(root / "alpine-notices.tar.gz") as archive:
        alpine_notice_members = len(archive.getmembers())
    images = {}
    for role in ("updater", "web"):
        image, = json.loads((root / (role + "-image.json")).read_text())
        images[role] = {"id": image["Id"], "repo_digests": image.get("RepoDigests") or [],
                        "architecture": image.get("Architecture"),
                        "layers": image["RootFS"]["Layers"],
                        "labels": image.get("Config", {}).get("Labels") or {}}
    result = {"review_status": "incomplete", "images": images,
              "debian_packages": debian, "alpine_packages": alpine,
              "missing_debian_copyright_paths": missing,
              "alpine_notice_archive_member_count": alpine_notice_members,
              "source_candidates": source_candidates(debian, alpine),
              "limitations": ["Source candidates are not verified downloads.",
                              "Package labels do not resolve file-level licenses.",
                              "Base image and all distributed layers require separate review.",
                              "Local image IDs are not registry manifest digests."]}
    (root / "inventory.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    files = sorted(p for p in root.iterdir() if p.is_file() and p.name != "SHA256SUMS")
    (root / "SHA256SUMS").write_text("".join(
        hashlib.sha256(p.read_bytes()).hexdigest() + "  " + p.name + "\n" for p in files))
    print("Debian packages:", len(debian))
    print("Alpine packages:", len(alpine))
    print("Missing Debian copyright paths:", len(missing))
    print("Source candidates:", len(result["source_candidates"]))
    print("Review status: incomplete (manual source and notice review required)")


if __name__ == "__main__":
    main()
