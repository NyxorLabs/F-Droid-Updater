# F-Droid Updater

[![CI](https://github.com/NyxorLabs/F-Droid-Updater/actions/workflows/ci.yml/badge.svg)](https://github.com/NyxorLabs/F-Droid-Updater/actions/workflows/ci.yml)

[Русский](README.ru.md) · [Installation](docs/INSTALL.md) · [Security](docs/SECURITY-REVIEW.md) · [Changelog](CHANGELOG.md)

Self-hosted F-Droid repository for Android APKs published on GitHub. Select applications in a web administration interface, download releases automatically, verify APK signatures, and deliver signed repository indexes to F-Droid. APKs are never modified or re-signed.

**Stable:** [2.0.0](https://github.com/NyxorLabs/F-Droid-Updater/releases/tag/v2.0.0) (legacy two-image installation).  
**Current development:** 2.1.0 (unpublished stable candidate for Linux/amd64, single-container architecture). The numeric VERSION is not evidence of publication. Until a separately approved release is published, use the [published release versions](https://github.com/NyxorLabs/F-Droid-Updater/releases). The existing stable release and latest aliases remain unchanged.

## Features

- Russian/English web administration, source discovery, variant selection, pause/resume and removal.
- Stable, all releases, pre-release-only or fixed release tag; independent retention of APK variants.
- Original Android signer pinning, package/version checks, SHA-256 verification, optional or policy-required detached GPG verification, and rollback protection.
- Signed F-Droid indexes, atomic snapshot publication and guarded retention.
- Compact public catalog, version/ABI selection, local APK-derived icons, and enlargeable onboarding QR code.
- One non-root container; persistent storage, optional separate APK dataset and optional private administration port.

## Install 2.1 (new repository)

Use the [installation guide](docs/INSTALL.md) for a new Docker Compose or TrueNAS Custom App deployment. No separate setup service is required. Download the matching release's compose.truenas.yml, set a unique administrator password, keep /data persistent and configure HTTPS via a trusted reverse proxy. Start the container, open /admin/, enter the public HTTPS address, choose a GitHub repository and update channel, inspect APK choices and confirm trusted signing identity. The repository initializes when the worker processes configured sources.

The default internal port is 8080; the example maps it to host localhost:18091. The optional isolated admin listener is configured with FDROID_ADMIN_PORT. For a populated repository, back up all persistent mounts before replacing the container.

The 2.0.0 installation and migration instructions remain available at the [v2.0.0 tag](https://github.com/NyxorLabs/F-Droid-Updater/tree/v2.0.0/docs). Importing an old production repository into 2.1 managed mode is **not part of the current release acceptance**; do not point a fresh installation at legacy storage.

## Security and limitations

Run as a nonzero UID/GID with writable persistent mounts, dropped capabilities, read-only root filesystem and writable /tmp. Use HTTPS for administration and restrict it to a trusted network. First-use trust does not prove a developer's identity: independently verify the certificate. Back up the entire persistent data and any separate APK mount, including the original signing key and publication floor. The browser does not verify signed indexes; F-Droid does. A full rollback of all storage to a consistent older backup cannot independently prove freshness.

The static XML icon fallback supports a bounded subset of Android drawables, not arbitrary Android resources or exact device-specific rendering. Unsupported icons use the catalog placeholder. Its subprocess confinement does not isolate all other APK parsers. CI blocks fixable HIGH/CRITICAL dependency findings; unfixed findings remain a risk. See the [security review](docs/SECURITY-REVIEW.md).

## Development

```bash
docker build --target test .
docker build --target integration -t fdroid-updater-integration .
docker run --rm --network none --read-only --cap-drop ALL \
  --security-opt no-new-privileges:true --tmpfs /tmp:mode=1777,size=512m \
  fdroid-updater-integration python3 -m unittest discover -s integration -v
node --test tests-web/*.test.js
```

## License

Project-owned code is [GPL-3.0-only](LICENSE). Third-party components retain their licenses, including fdroidserver (AGPL-3.0-or-later), whose Python modules the index-generation adapter uses. The [release archives](https://github.com/NyxorLabs/F-Droid-Updater/releases) provide version-specific source materials and notices. See [third-party notices](THIRD_PARTY_NOTICES.md) and [distribution requirements](docs/LICENSING.md). The project does not grant rights to redistribute third-party APKs. This is an independent project, not an official F-Droid service.
