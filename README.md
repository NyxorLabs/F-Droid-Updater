# F-Droid Updater

Universal self-hosted F-Droid repository updater by NyxorLabs.

**Current version: 2.0.0-alpha.1 — development only.**

## Scope of this release

- A typed, validated YAML list of GitHub-hosted Android apps.
- Deterministic stable-release APK selection, including v2rayNG F-Droid ARM64 and official Lagrange Reader universal APK.
- Unit tests, a non-root Docker image, Compose smoke test and GitHub Actions publication to GHCR.

Alpha.1 does not fetch releases, download APKs, check APK signatures, generate an F-Droid index, prune files, or run a scheduler. The container validates configuration and exits. It is not a replacement for a working F-Droid repository.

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

The updater will preserve upstream APK signatures. Repository signing keys are separate from APK signing keys. Never commit signing keys, credentials, real repository data or downloaded APKs. Do not mount production repository data in Alpha.1. Migration must preserve the existing index signing key, repository URL, APKs and metadata; test a copy before switching containers. No migration or destructive cleanup is implemented yet.

## License

A project license has not yet been selected. Do not assume permission to redistribute or modify this project outside the rights granted by GitHub's terms.
