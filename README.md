# F-Droid Updater

Universal self-hosted F-Droid repository updater by NyxorLabs.

**Current version: 2.0.0-alpha.4 — development only.**

## Scope of this release

- A typed, validated YAML list of GitHub-hosted Android apps.
- Deterministic stable-release APK selection, including v2rayNG F-Droid ARM64 and official Lagrange Reader universal APK.
- Unit tests, a non-root Docker image, Compose smoke test and GitHub Actions publication to GHCR.

Alpha.2 adds stable release discovery through the GitHub API, bounded HTTPS downloads, optional GitHub API token, retry on transient network failures, rate-limit diagnostics, atomic staging, SHA-256 receipts and integrity-checked reuse. The token is never attached to APK downloads. SHA-256 from GitHub is checked when available; otherwise a local digest is recorded, not an upstream authenticity guarantee.

Alpha.3 adds apksigner and aapt inspection, explicit trusted signer pins, Android application ID checks, a persistent versionCode/digest ledger, and logical quarantine decisions. APKs are never re-signed. Alpha.4 builds signed test-only F-Droid snapshots using Debian fdroidserver, rechecks the approved package bytes, validates the signed entry and exact indexed package set, then atomically switches a local current symlink. No production web server, retention or scheduler is implemented.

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

## APK verification (Alpha.3)

    docker compose run --rm updater inspect
    docker compose run --rm updater verify

`inspect` downloads and reports the signature and package metadata but never trusts a new certificate automatically. Independently confirm the SHA-256 of the signer using a trusted upstream APK (or an already trusted installed APK), then set `signer_sha256` for each application in your local configuration. The example pins are null intentionally. `verify` fails closed without a pin or when the package, signature, digest or version policy fails. A persistent accepted.json ledger rejects downgrades and different bytes with the same versionCode after the first acceptance; it is not seeded from the existing production repo yet. Signer rotation and multiple signers are unsupported. Rejected files remain in non-public staging with a quarantined verification.json record. Staged and verified APKs must not be exposed via nginx in this version. Back up the staging volume to retain its ledger. Tool output and ledger are not a substitute for checking the production repository during migration.

## Isolated signed test repository (Alpha.4)

After configuring independently verified signer pins and successfully running verify for every configured app:

    docker compose run --rm updater init-test
    docker compose run --rm updater publish-test

The first command generates a NEW test-only key in a separate named volume, never touching an existing signing key. It refuses to initialize a nonempty directory. Keep that key private. The default repository URL is intentionally non-routable; specify --test-url https://test.example/fdroid/repo before init-test if needed. Reinitialization cannot change URL or overwrite the key. If interrupted during initialization, inspect the test volume; do not delete any production files.

publish-test runs offline against local acceptance records. It creates a private snapshot with only the latest accepted APK per configured app, verifies signatures, names, SHA-256 and versionCode again, signs via fdroid update --create-metadata, verifies entry.jar against the test key and validates index-v2 against the accepted APKs. index-v1.jar is also required to exist. The current symlink switches only after success. Older test snapshots are kept; retention across published versions and cleanup will be implemented in Alpha.5. No web service is provided yet. Do not mount the test volume root in nginx: it contains the signing key and private metadata. The test fingerprint is NOT the existing production fingerprint. This is not a migration tool.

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

The updater will preserve upstream APK signatures. Repository signing keys are separate from APK signing keys. Never commit signing keys, credentials, real repository data or downloaded APKs. Do not mount production repository data in Alpha.4. Migration must preserve the existing index signing key, repository URL, APKs and metadata; test a copy before switching containers. No migration or destructive cleanup is implemented yet.

## License

A project license has not yet been selected. Do not assume permission to redistribute or modify this project outside the rights granted by GitHub's terms.
