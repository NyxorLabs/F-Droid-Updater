# F-Droid Updater

[![CI](https://github.com/NyxorLabs/F-Droid-Updater/actions/workflows/ci.yml/badge.svg)](https://github.com/NyxorLabs/F-Droid-Updater/actions/workflows/ci.yml)

[Русский](README.ru.md) · [Installation](docs/INSTALL.md) · [Migration](docs/MIGRATION.md) · [Changelog](CHANGELOG.md)

Self-hosted F-Droid repository for Android applications published on GitHub. Automatically mirror selected APK releases, verify developer signatures, sign the repository indexes and serve updates to F-Droid clients. The original APKs are not modified or re-signed.

**Stable: [2.0.0](https://github.com/NyxorLabs/F-Droid-Updater/releases/tag/v2.0.0)** — tested Docker images published to GHCR (linux/amd64).

## Features

- Scheduled GitHub release discovery with per-app APK filename filters and version retention.
- Android signing certificate pinning, package and version verification, SHA-256 checks and optional detached OpenPGP verification (mandatory for the configured v2rayNG F-Droid package).
- Signed F-Droid indexes, atomic snapshot publication and guarded cleanup.
- Responsive Russian/English repository page, app catalog, APK links and QR code.
- Configurable name, description and transparent PNG icon without changing the repository identity; the browser favicon follows the selected icon.
- Docker Compose deployment, healthchecks, logs and offline integrity verification.
- Migration using an existing repository key and signed history.

## Quick start

For an existing repository, follow the migration/upgrade guide instead of setup.

Requirements: Linux host, Docker Engine and Docker Compose v2, sufficient disk space for APKs and snapshots, an HTTPS domain and TLS reverse proxy, independently verified application signing fingerprints.

Create a new installation directory. Download the matching release files (do not mix versions):

```bash
mkdir -p /opt/fdroid-fresh
cd /opt/fdroid-fresh
BASE=https://raw.githubusercontent.com/NyxorLabs/F-Droid-Updater/v2.0.0
curl -fsSL "$BASE/compose.install.yml" -o compose.yml
curl -fsSL "$BASE/apps.example.yml" -o apps.example.yml
curl -fsSL "$BASE/install.env.example" -o .env
chmod 600 .env
install -d -o 10001 -g 10001 -m 0700 fresh-data fresh-data/upstream
chmod 644 apps.example.yml
```

For reproducible deployment, replace v2.0.0 in BASE with the chosen release's commit SHA. Edit .env and apps.example.yml before running setup. Never use an existing repository directory or Compose project for a new installation.

### Environment variables

| Variable | Default | Description |
| --- | --- | --- |
| COMPOSE_PROJECT_NAME | Set in example: fdroid-fresh | Unique project name; determines volume names. Keep unchanged after installation. |
| FDROID_REPO_URL | None (required for setup) | Public HTTPS repository URL ending in /repo or /fdroid/repo. |
| FDROID_REPO_NAME | F-Droid | Initial repository name. |
| FDROID_REPO_DESCRIPTION | Original developer-signed Android APKs. | Initial repository description. |
| FDROID_BIND_ADDRESS | 127.0.0.1 | Private HTTP listen address reachable by your reverse proxy. |
| FDROID_PORT | 18090 | Host HTTP port. |
| UPDATE_INTERVAL_SECONDS | 21600 | Seconds between cycles (300–604800). |
| GITHUB_TOKEN | Empty | Optional GitHub API token, not used for APK downloads. Keep private. |

### Applications

Edit apps.example.yml. Each application requires the Android application ID, GitHub owner/repository, APK filename regular expression, retained version count and an independently trusted lowercase SHA-256 signer fingerprint. Use an optional uppercase GPG primary fingerprint and corresponding trusted public key in fresh-data/upstream/<application-id>.asc when required. Example signer pins are intentionally null. Do not copy unverified fingerprints from an APK or automatically trust a key supplied by the release you are verifying.

See [example configuration](apps.example.yml) and [installation instructions](docs/INSTALL.md).

### Initialize and run

```bash
docker compose pull
docker compose run --rm setup
docker compose up -d
docker compose ps
```

Setup creates a new key and the initial signed repository. It must return status installed. Back up the initialized directory and named volumes securely before starting normal services. Never run setup again on an installed repository. If setup fails after generating a key, preserve all files and consult the recovery instructions.

Configure HTTPS on your reverse proxy and forward to the configured private HTTP listener. Open your domain in a browser and add the connection link or scan the QR code in F-Droid, verifying the fingerprint independently.

## Operations

```bash
docker compose logs --tail=50 updater
docker compose exec updater python3 -m updater status
```

Stop the updater before manual maintenance:

```bash
docker compose stop updater
docker compose run --rm --no-deps updater migration-check
docker compose run --rm --no-deps updater migration-cycle
docker compose run --rm --no-deps updater migration-prune
docker compose up -d
```

migration-prune is a dry run unless --apply is explicitly supplied. Automatic cleanup is opt-in. Never use docker compose down -v on an existing repository. See [installation and operations](docs/INSTALL.md), [branding](docs/FRESH-INSTALL.md#changing-existing-branding-rc23), and [deployment and recovery](docs/DEPLOYMENT.md).

## Existing repositories

Do not use the setup service to import an existing repository. Use the [migration guide](docs/MIGRATION.md) and [deployment and recovery guide](docs/DEPLOYMENT.md) with a consistent read-only baseline, the original private signing key, independently verified fingerprints and the same public HTTPS URL.

## Security and limitations

- The updater runs as UID 10001. The web service receives only the public snapshot volume, read-only.
- An invalid APK, signature or publication floor blocks new publication; the previous snapshot remains available.
- The web page is not a cryptographic verifier. F-Droid clients verify the signed indexes.
- Preserve the original signing identity, configuration, baseline, publication floor and all volumes in backups. An internally consistent older backup cannot independently prove freshness.
- CI checks Git history, tests signed fixtures and scans both Docker images. Unfixed HIGH/CRITICAL dependency findings remain; see [security review](docs/SECURITY-REVIEW.md).
- Public GitHub releases are supported; no automatic trust of signers, key rotation or same-version replacement.

## Development

```bash
docker build --target test .
docker build --target integration -t fdroid-updater-integration .
docker run --rm --network none fdroid-updater-integration python3 -m unittest discover -s integration -v
node --test tests-web/*.test.js
```

## License

Project-owned code is licensed under the [GNU General Public License, version 3 only (GPL-3.0-only)](LICENSE). Copyright (c) 2026 F-Droid Updater contributors. Third-party components and mirrored applications retain their own licenses. fdroidserver is AGPL-3.0-or-later. Current development uses its external CLI and an independent index verifier; the published 2.0.0 release uses its Python modules and retains the corresponding GPL/AGPL obligations. See [third-party notices](THIRD_PARTY_NOTICES.md) and [distribution requirements](docs/LICENSING.md). The project does not grant redistribution rights for third-party APKs.

Version-specific source and license materials: [release archive](https://github.com/NyxorLabs/F-Droid-Updater/releases/download/v2.0.0/third-party-sources-2.0.0.tar.gz). Docker image digests are recorded in the [release notes](https://github.com/NyxorLabs/F-Droid-Updater/releases/tag/v2.0.0).
