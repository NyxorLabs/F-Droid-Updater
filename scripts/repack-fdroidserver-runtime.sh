#!/bin/sh
# Specialize the Debian fdroidserver dependency for repository update/signing.
# The complete original payload is retained; build commands are unsupported.
set -eu
test "$#" = 1
output=$1
case "$output" in /*) ;; *) exit 1 ;; esac
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cd "$work"
apt-get download fdroidserver
set -- ./fdroidserver_*.deb
test "$#" = 1
test -f "$1"
original=$1
test "$(dpkg-deb -f "$original" Package)" = fdroidserver
test "$(dpkg-deb -f "$original" Architecture)" = all
version=$(dpkg-deb -f "$original" Version)
printf '%s\n' "$version" | grep -Eq '^2\.4\.2-[0-9][A-Za-z0-9.+~]*$'
source=$(dpkg-deb -f "$original" Source)
case "$source" in
    ""|fdroidserver) source_version=$version ;;
    "fdroidserver ("*")")
        source_version=${source#* (}
        source_version=${source_version%)}
        ;;
    *) echo "Unexpected fdroidserver source: $source" >&2; exit 1 ;;
esac
printf '%s\n' "$source_version" | grep -Eq '^2\.4\.2-[0-9][A-Za-z0-9.+~]*$'
depends=$(dpkg-deb -f "$original" Depends)
old='default-jdk-headless | java-compiler'
# Replace exactly one whole dependency clause; retain all other constraints.
case "$depends" in
    *", $old, "*) ;;
    *) echo "Unexpected fdroidserver Java dependency: $depends" >&2; exit 1 ;;
esac
new_depends=$(printf '%s\n' "$depends" | sed 's/, default-jdk-headless | java-compiler, /, default-jre-headless, fdroid-updater-jarsigner, /')
test "$new_depends" != "$depends"
case "$new_depends" in *"$old"*) exit 1 ;; esac
new_version="$version+nyxor1"
dpkg-deb --raw-extract "$original" package
control=package/DEBIAN/control
sed -i -e "s/^Version: .*/Version: $new_version/" -e "s/^Depends: .*/Depends: $new_depends/" "$control"
if grep -q '^Source:' "$control"; then
    sed -i "s/^Source: .*/Source: fdroidserver ($source_version)/" "$control"
else
    sed -i "/^Package: /a Source: fdroidserver ($source_version)" "$control"
fi
dpkg-deb --root-owner-group --build package "$output"
test "$(dpkg-deb -f "$output" Version)" = "$new_version"
test "$(dpkg-deb -f "$output" Source)" = "fdroidserver ($source_version)"
test "$(dpkg-deb -f "$output" Depends)" = "$new_depends"
dpkg-deb -x "$original" original-files
dpkg-deb -x "$output" repacked-files
diff -r --no-dereference original-files repacked-files
printf 'fdroidserver binary %s; Debian source %s; runtime dependency profile %s\n' "$version" "$source_version" "$new_version"
