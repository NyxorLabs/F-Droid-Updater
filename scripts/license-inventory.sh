#!/usr/bin/env bash
# Collect evidence from clean images; no live repository mounts.
set -euo pipefail
umask 077
if [[ $# != 3 ]]; then
    echo "Usage: $0 UPDATER_IMAGE WEB_IMAGE OUTPUT_DIR" >&2
    exit 2
fi
updater=$(docker image inspect --format '{{.Id}}' "$1")
web=$(docker image inspect --format '{{.Id}}' "$2")
out=$3
mkdir -p "$out"
test -z "$(ls -A "$out")"
run() {
    docker run --rm --network none --read-only --cap-drop ALL \
        --security-opt no-new-privileges:true "$@"
}
docker image inspect "$updater" > "$out/updater-image.json"
docker image inspect "$web" > "$out/web-image.json"
run --entrypoint dpkg-query "$updater" -W \
    '-f=${Package}\t${Version}\t${source:Package}\t${source:Version}\t${Architecture}\t${Installed-Size}\n' \
    > "$out/debian-packages.tsv"
run --entrypoint tar "$updater" -czf - -C /usr/share doc common-licenses \
    > "$out/debian-notices.tar.gz"
run --entrypoint cat "$web" /lib/apk/db/installed > "$out/alpine-installed.txt"
run --entrypoint cat "$web" /etc/apk/repositories > "$out/alpine-repositories.txt"
run --entrypoint sh "$web" -c '
    set --
    for dir in /usr/share/licenses /usr/share/doc; do
        if [ -d "$dir" ]; then set -- "$@" "${dir#/}"; fi
    done
    if [ "$#" -gt 0 ]; then
        tar -czf - -C / "$@"
    else
        tar -czf - -T /dev/null
    fi
' > "$out/alpine-notices.tar.gz"
run --entrypoint cat "$updater" /usr/share/doc/fdroid-updater/LICENSE > "$out/updater-project-license.txt"
run --entrypoint cat "$web" /usr/share/doc/fdroid-updater/LICENSE > "$out/web-project-license.txt"
cmp LICENSE "$out/updater-project-license.txt"
cmp LICENSE "$out/web-project-license.txt"
python3 scripts/license-inventory.py "$out"
