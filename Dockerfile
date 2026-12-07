ARG BASE_IMAGE=debian:13-slim
FROM ${BASE_IMAGE} AS java-build
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get upgrade -y  \
    && apt-get install -y --no-install-recommends default-jdk-headless
WORKDIR /build
COPY java/VerifyIndex.java ./
RUN javac --release 21 -d /build VerifyIndex.java
COPY scripts/package-jarsigner.sh ./
RUN sh package-jarsigner.sh /build/jarsigner.deb

FROM ${BASE_IMAGE} AS base
# Choose the supported lightweight FontTools assignment-solver dependency
# before APT resolves the rest of the runtime packages.
RUN --mount=type=bind,source=scripts/repack-apksigner-headless.sh,target=/tmp/repack-apksigner-headless.sh,readonly \
    --mount=type=bind,source=scripts/repack-androguard-parser.sh,target=/tmp/repack-androguard-parser.sh,readonly \
    --mount=type=bind,source=scripts/repack-fdroidserver-runtime.sh,target=/tmp/repack-fdroidserver-runtime.sh,readonly \
    --mount=type=bind,from=java-build,source=/build/jarsigner.deb,target=/tmp/jarsigner.deb,readonly \
    printf '%s\n' 'path-exclude=/usr/share/unicode/BidiTest.txt' 'path-exclude=/usr/share/unicode/BidiCharacterTest.txt' > /etc/dpkg/dpkg.cfg.d/99-fdroid-updater-test-data \
    && apt-get update && DEBIAN_FRONTEND=noninteractive apt-get upgrade -y \
    && apt-get install -y --no-install-recommends python3-munkres \
    && sh /tmp/repack-apksigner-headless.sh /tmp/apksigner-headless.deb \
    && sh /tmp/repack-androguard-parser.sh /tmp/androguard-parser.deb \
    && sh /tmp/repack-fdroidserver-runtime.sh /tmp/fdroidserver-runtime.deb \
    && apt-get install -y --no-install-recommends \
    /tmp/apksigner-headless.deb /tmp/androguard-parser.deb /tmp/fdroidserver-runtime.deb /tmp/jarsigner.deb python3 python3-yaml python3-waitress ca-certificates aapt default-jre-headless gnupg python3-qrcode libnss-wrapper libcairo2 python3-fonttools libseccomp2 \
    && test "$(dpkg-query -W -f='${db:Status-Status}' python3-munkres)" = installed \
    && test "$(dpkg-query -W -f='${db:Status-Status}' python3-scipy 2>/dev/null || true)" != installed \
    && test "$(dpkg-query -W -f='${source:Package}' apksigner)" = android-platform-tools-apksig \
    && case "$(dpkg-query -W -f='${Version}' apksigner)" in *+nyxor1) true;; *) false;; esac \
    && for package in default-jre openjdk-21-jre libllvm19 mesa-libgallium libgtk-3-0t64; do \
         test "$(dpkg-query -W -f='${db:Status-Status}' "$package" 2>/dev/null || true)" != installed || exit 1; \
       done \
    && test "$(dpkg-query -W -f='${source:Package}' androguard)" = androguard \
    && case "$(dpkg-query -W -f='${Version}' androguard)" in *+nyxor1) true;; *) false;; esac \
    && for package in python3-ipython python3-matplotlib python3-networkx python3-pydot; do \
         test "$(dpkg-query -W -f='${db:Status-Status}' "$package" 2>/dev/null || true)" != installed || exit 1; \
       done \
    && python3 -c 'from androguard.core.bytecodes.apk import APK; from androguard.core.bytecodes.axml import AXMLParser, ARSCParser; from fdroidserver import common, update' \
    && test "$(dpkg-query -W -f='${source:Package}' fdroidserver)" = fdroidserver \
    && case "$(dpkg-query -W -f='${Version}' fdroidserver)" in *+nyxor1) true;; *) false;; esac \
    && test "$(dpkg-query -W -f='${source:Package}' fdroid-updater-jarsigner)" = openjdk-21 \
    && test "$(dpkg-query -W -f='${source:Version}' fdroid-updater-jarsigner)" = "$(dpkg-query -W -f='${source:Version}' openjdk-21-jre-headless)" \
    && for package in default-jdk-headless openjdk-21-jdk-headless; do \
         test "$(dpkg-query -W -f='${db:Status-Status}' "$package" 2>/dev/null || true)" != installed || exit 1; \
       done \
    && ! command -v javac \
    && jar --version \
    && jarsigner -help >/dev/null \
    && keytool -help >/dev/null 2>&1 \
    && test ! -e /usr/share/unicode/BidiTest.txt \
    && test ! -e /usr/share/unicode/BidiCharacterTest.txt \
    && test -s /usr/share/unicode/UnicodeData.txt \
    && test -s /usr/share/doc/unicode-data/copyright \
    && apt-get check \
    && test -z "$(dpkg --audit)" \
    && rm -f /tmp/apksigner-headless.deb /tmp/androguard-parser.deb /tmp/fdroidserver-runtime.deb \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 updater \
    && useradd --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin updater \
    && groupadd --gid 568 apps \
    && useradd --uid 568 --gid 568 --no-create-home --home-dir /tmp --shell /usr/sbin/nologin apps
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN install -d -o 10001 -g 10001 -m 0700 /staging /fdroid-test /state /bootstrap /config \
    && install -d -o 10001 -g 10001 -m 0755 /data /data/repository
RUN install -d -o 10001 -g 10001 -m 0700 /migration-private \
    && install -d -o 10001 -g 10001 -m 0755 /migration-public
WORKDIR /app
COPY LICENSE THIRD_PARTY_NOTICES.md /usr/share/doc/fdroid-updater/
COPY LICENSES/ /usr/share/doc/fdroid-updater/LICENSES/
COPY VERSION ./
COPY updater/ updater/
COPY --from=java-build /build/VerifyIndex.class java/VerifyIndex.class
COPY web/ web/
ARG SOURCE_REVISION
ENV FDROID_SOURCE_REVISION=${SOURCE_REVISION}
RUN version="$(cat VERSION)" \
    && printf '%s\n' "$version" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+(-[a-z]+(\.[0-9]+)+)?$' \
    && sed -i "s|F-Droid-Updater/releases/tag/v2.0.0|F-Droid-Updater/releases/tag/v$version|" web/index.html \
    && if [ -n "$SOURCE_REVISION" ]; then \
         printf '%s\n' "$SOURCE_REVISION" | grep -Eq '^[0-9a-f]{40}$' \
         && sed -i "s|https://github.com/NyxorLabs/F-Droid-Updater\" data-i18n=\"source\"|https://github.com/NyxorLabs/F-Droid-Updater/tree/$SOURCE_REVISION\" data-i18n=\"source\"|" web/index.html \
         && grep -Fq "F-Droid-Updater/tree/$SOURCE_REVISION" web/index.html; \
       fi
USER 10001:10001

FROM base AS test
COPY apps.example.yml ./
COPY tests/ tests/
COPY scripts/release-sources.py scripts/release-sources.py
RUN fdroid --version && apksigner version && aapt version && python3 -m unittest discover -s tests -v && python3 -m updater --config apps.example.yml validate

FROM test AS integration
USER root
RUN apt-get update && apt-get install -y --no-install-recommends android-framework-res \
    && rm -rf /var/lib/apt/lists/*
COPY integration/ integration/
USER 10001:10001

FROM base AS runtime
LABEL org.opencontainers.image.source="https://github.com/NyxorLabs/F-Droid-Updater"
LABEL org.opencontainers.image.licenses="GPL-3.0-only"
LABEL org.opencontainers.image.title="F-Droid Updater"
# CI supplies the OCI version label from the single VERSION file.
EXPOSE 8080
ENTRYPOINT ["python3", "-m", "updater.runtime"]
CMD ["web"]
