#!/bin/bash
set -euo pipefail

# Pin the official release archive by its GitHub-published SHA-256.
VERSION=0.77.0
SHA=c9504e6ff8184b91e8e7266c84ad8538f76347f1e5488e07cb083855883cd9a6
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
curl --fail --silent --show-error --location --retry 3 \
  "https://github.com/aquasecurity/trivy/releases/download/v$VERSION/trivy_${VERSION}_Linux-64bit.tar.gz" \
  -o "$work/trivy.tar.gz"
printf '%s  %s\n' "$SHA" "$work/trivy.tar.gz" | sha256sum --check
tar -xzf "$work/trivy.tar.gz" -C "$work" trivy
docker save "$1" -o "$work/image.tar"
# Report all HIGH/CRITICAL vulnerabilities; only those with a fix block publication.
"$work/trivy" image --input "$work/image.tar" --scanners vuln \
  --severity HIGH,CRITICAL --format table --exit-code 0
"$work/trivy" image --input "$work/image.tar" --scanners vuln \
  --severity HIGH,CRITICAL --ignore-unfixed --format table --exit-code 1

# Preserve full machine-readable findings from this same tested image.
if [[ -n "${2:-}" ]]; then
  "$work/trivy" image --input "$work/image.tar" --scanners vuln \
    --severity HIGH,CRITICAL --list-all-pkgs --format json --exit-code 0 --output "$2"
  test -s "$2"
  docker run --rm --network none --read-only --entrypoint dpkg-query "$1" \
    -W -f='${binary:Package}\t${source:Package}\t${source:Version}\n' \
    apksigner androguard fdroidserver fdroid-updater-jarsigner openjdk-21-jre-headless > "$work/source-inventory.tsv"
  python3 "$(dirname "$0")/verify-scanned-sources.py" "$2" "$work/source-inventory.tsv"
fi
