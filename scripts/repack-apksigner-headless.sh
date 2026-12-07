#!/bin/sh
# Debian bug #1152845: https://bugs.debian.org/1152845
# Repackage the authenticated binary; preserve its original source identity.
set -eu
test "$#" = 1
output=$1
case "$output" in /*) ;; *) exit 1 ;; esac
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cd "$work"
apt-get download apksigner
set -- ./apksigner_*.deb
test "$#" = 1
test -f "$1"
original=$1
test "$(dpkg-deb -f "$original" Package)" = apksigner
test "$(dpkg-deb -f "$original" Architecture)" = all
version=$(dpkg-deb -f "$original" Version)
printf '%s\n' "$version" | grep -Eq '^[0-9][A-Za-z0-9.+:~\-]*$'
source=$(dpkg-deb -f "$original" Source)
case "$source" in
    android-platform-tools-apksig) source_version=$version ;;
    "android-platform-tools-apksig ("*")")
        source_version=${source#* (}
        source_version=${source_version%)}
        ;;
    *) echo "Unexpected APKSigner source: $source" >&2; exit 1 ;;
esac
printf '%s\n' "$source_version" | grep -Eq '^[0-9][A-Za-z0-9.+:~\-]*$'
old='default-jre | java8-runtime | java9-runtime | java10-runtime | java11-runtime'
depends=$(dpkg-deb -f "$original" Depends)
case "$depends" in
    "$old, "*) ;;
    *) echo "Unexpected APKSigner dependencies: $depends" >&2; exit 1 ;;
esac
new_depends="default-jre-headless | default-jre, ${depends#"$old, "}"
new_version="$version+nyxor1"
dpkg-deb --raw-extract "$original" package
control=package/DEBIAN/control
sed -i \
    -e "s/^Version: .*/Version: $new_version/" \
    -e "s/^Source: .*/Source: android-platform-tools-apksig ($source_version)/" \
    -e "s/^Depends: .*/Depends: $new_depends/" \
    "$control"
dpkg-deb --root-owner-group --build package "$output"
test "$(dpkg-deb -f "$output" Version)" = "$new_version"
test "$(dpkg-deb -f "$output" Source)" = "android-platform-tools-apksig ($source_version)"
test "$(dpkg-deb -f "$output" Depends)" = "$new_depends"
dpkg-deb -x "$original" original-files
dpkg-deb -x "$output" repacked-files
diff -r --no-dereference original-files repacked-files
printf 'APKSigner binary %s; Debian source %s; dependency-only repack %s\n' \
    "$version" "$source_version" "$new_version"
