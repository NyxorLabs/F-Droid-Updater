#!/bin/sh
# Parser-only dependency profile for F-Droid Updater.
# Retain the authenticated Debian payload and exact upstream source identity.
# This is NOT a general-purpose Androguard reverse-engineering environment.
set -eu
test "$#" = 1
output=$1
case "$output" in /*) ;; *) exit 1 ;; esac
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cd "$work"
apt-get download androguard
set -- ./androguard_*.deb
test "$#" = 1
test -f "$1"
original=$1
test "$(dpkg-deb -f "$original" Package)" = androguard
test "$(dpkg-deb -f "$original" Architecture)" = all
version=$(dpkg-deb -f "$original" Version)
printf '%s\n' "$version" | grep -Eq '^3\.4\.0~a1-[0-9][A-Za-z0-9.+~]*$'
source=$(dpkg-deb -f "$original" Source)
case "$source" in
    ""|androguard) source_version=$version ;;
    "androguard ("*")")
        source_version=${source#* (}
        source_version=${source_version%)}
        ;;
    *) echo "Unexpected Androguard source: $source" >&2; exit 1 ;;
esac
printf '%s\n' "$source_version" | grep -Eq '^3\.4\.0~a1-[0-9][A-Za-z0-9.+~]*$'
# Fail closed on changes to the complete dependency list; no wildcard deletion.
depends=$(dpkg-deb -f "$original" Depends)
expected='python3-asn1crypto, python3-click, python3-colorama, python3-ipython, python3-lxml, python3-magic, python3-matplotlib, python3-networkx, python3-oscrypto, python3-pydot, python3-pygments, python3-yaml, python3:any'
test "$depends" = "$expected" || { echo "Unexpected Androguard dependencies: $depends" >&2; exit 1; }
new_depends='python3-asn1crypto, python3-click, python3-colorama, python3-lxml, python3-magic, python3-oscrypto, python3-pygments, python3-yaml, python3:any'
new_version="$version+nyxor1"
dpkg-deb --raw-extract "$original" package
control=package/DEBIAN/control
sed -i \
    -e "s/^Version: .*/Version: $new_version/" \
    -e "s/^Depends: .*/Depends: $new_depends/" \
    "$control"
if grep -q '^Source:' "$control"; then
    sed -i "s/^Source: .*/Source: androguard ($source_version)/" "$control"
else
    sed -i "/^Package: /a Source: androguard ($source_version)" "$control"
fi
dpkg-deb --root-owner-group --build package "$output"
test "$(dpkg-deb -f "$output" Version)" = "$new_version"
test "$(dpkg-deb -f "$output" Source)" = "androguard ($source_version)"
test "$(dpkg-deb -f "$output" Depends)" = "$new_depends"
dpkg-deb -x "$original" original-files
dpkg-deb -x "$output" repacked-files
diff -r --no-dereference original-files repacked-files
printf 'Androguard binary %s; Debian source %s; parser dependency profile %s\n' \
    "$version" "$source_version" "$new_version"
