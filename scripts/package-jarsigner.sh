#!/bin/sh
# Package original Debian OpenJDK jar and jarsigner launchers, without the compiler.
# Retain the exact source identity and require its matching runtime version.
set -eu
test "$#" = 1
output=$1
case "$output" in /*) ;; *) exit 1 ;; esac
arch=$(dpkg --print-architecture)
jdk=openjdk-21-jdk-headless
jre=openjdk-21-jre-headless
version=$(dpkg-query -W -f='${Version}' "$jdk")
source=$(dpkg-query -W -f='${source:Package}' "$jdk")
source_version=$(dpkg-query -W -f='${source:Version}' "$jdk")
test "$source" = openjdk-21
test "$(dpkg-query -W -f='${Version}' "$jre")" = "$version"
printf '%s\n' "$version" "$source_version" | grep -Eq '^[0-9][A-Za-z0-9.+:~\-]*$'
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
pkg="$work/package"
mkdir -p "$pkg/usr/bin" "$pkg/DEBIAN"
for tool in jar jarsigner; do
    launcher="/usr/lib/jvm/java-21-openjdk-$arch/bin/$tool"
    test -x "$launcher"
    test "$(dpkg-query -S "$launcher")" = "$jdk:$arch: $launcher"
    install -D -m 0755 "$launcher" "$pkg$launcher"
    cmp "$launcher" "$pkg$launcher"
    ln -s "$launcher" "$pkg/usr/bin/$tool"
done
install -D -m 0644 "/usr/share/doc/$jdk/copyright" "$pkg/usr/share/doc/fdroid-updater-jarsigner/copyright"
# Retain upstream launcher manuals when installed in the builder.
for tool in jar jarsigner; do
    for doc in "/usr/lib/jvm/java-21-openjdk-$arch/man/man1/$tool.1.gz" "/usr/share/man/man1/$tool.1.gz"; do
        if test -f "$doc"; then
            install -D -m 0644 "$doc" "$pkg/usr/share/man/man1/$tool.1.gz"
            break
        fi
    done
done
cat > "$pkg/DEBIAN/control" <<EOF
Package: fdroid-updater-jarsigner
Version: $version+nyxor2
Source: openjdk-21 ($source_version)
Architecture: $arch
Maintainer: F-Droid Updater contributors
Depends: openjdk-21-jre-headless (= $version)
Conflicts: openjdk-21-jdk-headless
Description: Original OpenJDK jar and jarsigner launchers for F-Droid Updater
 Contains the original archive and signing launchers only; requires the matching Debian runtime.
EOF
dpkg-deb --root-owner-group --build "$pkg" "$output"
test "$(dpkg-deb -f "$output" Source)" = "openjdk-21 ($source_version)"
printf 'Jar and jarsigner launchers from %s %s; source %s\n' "$jdk" "$version" "$source_version"
