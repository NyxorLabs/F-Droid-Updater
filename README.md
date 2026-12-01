# F-Droid Updater

Universal self-hosted F-Droid repository updater by NyxorLabs.

**Current version: 2.0.0-alpha.2 — development only.**

## Scope of this release

- A typed, validated YAML list of GitHub-hosted Android apps.
- Deterministic stable-release APK selection, including v2rayNG F-Droid ARM64 and official Lagrange Reader universal APK.
- Unit tests, a non-root Docker image, Compose smoke test and GitHub Actions publication to GHCR.

Alpha.2 adds stable release discovery through the GitHub API, bounded HTTPS downloads, optional GitHub API token, retry on transient network failures, rate-limit diagnostics, atomic staging, SHA-256 receipts and integrity-checked reuse. The token is never attached to APK downloads. SHA-256 from GitHub is checked when available; otherwise a local digest is recorded, not an upstream authenticity guarantee.

APK package ID, versionCode and signer verification are not implemented yet. Do not install or publish staged APKs. No F-Droid indexing, retention or scheduler is implemented.

## Development

On Debian: install python3 and python3-yaml, then run:

    python3 -m unittest discover -s tests -v
    python3 -m updater --config apps.example.yml validate

Or use Docker:

    docker build --target test .
    docker build -t fdroid-updater:local .
    docker run --rm fdroid-updater:local --version

## Compose smoke test

Copy compose.yml and apps.example.yml into a separate test directory. After successful CI and GHCR publication:

    docker compose pull
    docker compose run --rm updater

Discover latest stable releases without downloading:

    docker compose run --rm updater discover

Download to the isolated named staging volume (not the published repository):

    docker compose run --rm updater stage

Optionally provide GITHUB_TOKEN via the environment for API requests. The current downloader targets public release assets only. Staged files are stored by configured app ID and GitHub asset ID. Each receipt records source, size, SHA-256 and unverified signature status. A failed transfer does not publish a partial APK. Existing staged files are rehashed before reuse. Without an upstream digest, reuse relies on unchanged asset identity, size and the local receipt; it cannot detect a same-ID, same-size upstream replacement. Rate limits cause a nonzero exit; rerun later. The maximum supported APK size is 2 GiB.

A private GHCR package may require docker login; do not put credentials in the Compose file.

## Roadmap

1. Alpha.1: configuration, selection, container and CI.
2. Alpha.2: GitHub release discovery and safe staged download.
3. Alpha.3: APK package/version/signer verification and quarantine.
4. Alpha.4: F-Droid index generation and publication.
5. Alpha.5: retention and safe cleanup.
6. Alpha.6: scheduler and operational diagnostics.
7. Alpha.7: documented migration and rollback.
8. Beta: integration, security and upgrade testing.

## Safety and migration

The updater will preserve upstream APK signatures. Repository signing keys are separate from APK signing keys. Never commit signing keys, credentials, real repository data or downloaded APKs. Do not mount production repository data in Alpha.2. Migration must preserve the existing index signing key, repository URL, APKs and metadata; test a copy before switching containers. No migration or destructive cleanup is implemented yet.

## License

A project license has not yet been selected. Do not assume permission to redistribute or modify this project outside the rights granted by GitHub's terms.
