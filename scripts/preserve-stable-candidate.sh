#!/usr/bin/env bash
# Preserve the tested candidate locally. No Docker commands, no publication.
set -euo pipefail
umask 077
if [[ $# != 1 || "$1" != /* ]]; then
    echo "Usage: bash preserve-stable-candidate.sh /absolute/private/directory" >&2
    exit 2
fi
dest="$1"
parent=$(dirname -- "$dest")
repo=NyxorLabs/F-Droid-Updater
run=47112717242
revision=71d28f7459d967338d031c47e01bea6c703181a1
archive_sha=d9fb8600c318d264e7ac841d6bb10094c4805a9234bed490511bae59802dad9d
updater_id=sha256:49f93c32e3fa79ae82dee2c5a7baa4a54a9b847b6e54c09c99af4f52d956139b
web_id=sha256:90d62461697e951e41f57e222285e019afc2dd499dbc7e7c5572e2e0fb74a1fc
for cmd in gh sha256sum df gzip mktemp; do
    command -v "$cmd" >/dev/null || { echo "Missing command: $cmd" >&2; exit 1; }
done
install -d -m 0700 -- "$parent"
if [[ -e "$dest" || -L "$dest" ]]; then
    echo "Destination already exists; refusing to overwrite: $dest" >&2
    exit 1
fi
available=$(df -Pk -- "$parent" | awk 'END {print $4}')
[[ "$available" =~ ^[0-9]+$ ]] && ((available >= 1048576)) || {
    echo "Need at least 1 GiB free in $parent" >&2
    exit 1
}
stage=$(mktemp -d -- "$parent/.fdroid-2.0.0.XXXXXXXX")
trap 'rm -rf -- "$stage"' EXIT
gh run download "$run" --repo "$repo" --name "stable-candidates-$revision" --dir "$stage"
(
    cd "$stage"
    for name in images.tar.gz updater-image-id.txt web-image-id.txt SHA256SUMS; do
        [[ -f "$name" && ! -L "$name" ]] || exit 1
    done
    printf '%s  images.tar.gz\n' "$archive_sha" | sha256sum -c
    test "$(cat updater-image-id.txt)" = "$updater_id"
    test "$(cat web-image-id.txt)" = "$web_id"
    # Verify an independently constructed checksum list; never trust paths from
    # a downloaded checksum file as commands or arbitrary read locations.
    sha256sum images.tar.gz updater-image-id.txt web-image-id.txt > VERIFIED-SHA256SUMS
    gzip -t images.tar.gz
    printf 'source_revision=%s\nci_run=%s\nupdater_id=%s\nweb_id=%s\npublication_approved=false\n' \
        "$revision" "$run" "$updater_id" "$web_id" > CANDIDATE.txt
    chmod 600 images.tar.gz updater-image-id.txt web-image-id.txt SHA256SUMS VERIFIED-SHA256SUMS CANDIDATE.txt
)
mv -T --no-clobber -- "$stage" "$dest"
test ! -e "$stage" || { echo "Destination appeared during download; not overwritten." >&2; exit 1; }
echo "Preserved exact tested candidate at $dest"
echo "No Docker images loaded, containers changed, or registry publication performed."
