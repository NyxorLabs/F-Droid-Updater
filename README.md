# F-Droid Updater

Universal self-hosted F-Droid repository updater by NyxorLabs.

**Current version: 2.0.0-rc.3.1 — release candidate.**

## Quick installation (RC.3)

For a new repository, copy [compose.install.yml](compose.install.yml) as compose.yml into a dedicated installation directory, together with [apps.example.yml](apps.example.yml) and [install.env.example](install.env.example). Follow [the installation guide](docs/INSTALL.md) to configure trusted signer pins, the public HTTPS URL and file permissions.

    docker compose pull
    docker compose run --rm setup
    docker compose up -d

Setup explicitly creates a new signing identity and signed initial snapshot, completes a verified update cycle and refuses nonempty repository volumes. The web image includes the landing page and Nginx routing, so no additional web files are required. The regular services do not automatically initialize a repository. Existing migrations retain their previous Compose files; do not run setup on existing data.

## Scope of this release

- A typed, validated YAML list of GitHub-hosted Android apps.
- Deterministic stable-release APK selection, including v2rayNG F-Droid ARM64 and official Lagrange Reader universal APK.
- Unit tests, a non-root Docker image, Compose smoke test and GitHub Actions publication to GHCR.

Alpha.2 adds stable release discovery through the GitHub API, bounded HTTPS downloads, optional GitHub API token, retry on transient network failures, rate-limit diagnostics, atomic staging, SHA-256 receipts and integrity-checked reuse. The token is never attached to APK downloads. SHA-256 from GitHub is checked when available; otherwise a local digest is recorded, not an upstream authenticity guarantee.

Alpha.3 adds apksigner and aapt inspection, explicit trusted signer pins, Android application ID checks, a persistent versionCode/digest ledger, and logical quarantine decisions. APKs are never re-signed. Alpha.4 builds signed test-only F-Droid snapshots using Debian fdroidserver, rechecks the approved package bytes, validates the signed entry and exact indexed package set, then atomically switches a local current symlink. Alpha.5 adds per-app retention and explicit test-only cleanup. Alpha.6 adds a serial test-only scheduler, persistent status, structured logs and optional guarded cleanup. Alpha.7 adds offline migration audit, candidate regeneration using the original repository key and isolated localhost-only Nginx preview. Production cutover and scheduling are not enabled.

RC.1.3 fixes relative redirects behind a TLS reverse proxy. Update the bind-mounted nginx/migration.conf as well as Compose image tags when upgrading.

RC.1.4 adds an offline `migration-check` command for initialized repositories and isolated restored copies. It checks the original signing identity, signed APK inventory, current snapshot and saved publication floor without publishing or deleting files. See [deployment and recovery](docs/DEPLOYMENT.md). RC.2 adds a separate fresh-install bootstrap that generates a new trusted baseline; see [fresh installation](docs/FRESH-INSTALL.md). It does not modify existing migrated installations.

RC.2.1 automatically creates connection links and QR images from the verified repository URL and certificate fingerprint for baselines without legacy onboarding files. An existing RC.2 repository without both files refreshes its signed snapshot on the next successful cycle. Existing authenticated legacy helpers remain unchanged.

RC.2.2 adds optional repository description and PNG icon at fresh initialization, and a Russian/English landing page using repository index branding. The language follows browser preferences or an explicit language selector. Existing repository identities and signed metadata are not changed by the web UI.

RC.2.3 adds optional branding.json and repo-icon.png inside the mounted private signing configuration directory. The next successful cycle publishes the desired name, description and icon in a verified signed snapshot without changing the repository key, URL or APK history. See [changing branding](docs/FRESH-INSTALL.md#changing-existing-branding-rc23).

## System package security updates

Image construction upgrades the installed Debian packages before dependency installation. CI refreshes the base image and rebuilds the publish image without cached layers; fixable HIGH/CRITICAL vulnerabilities still block publication. Unfixed vulnerabilities remain visible in Trivy reports. RC.1.2 builds a patched Nginx image from nginx:stable-alpine with apk upgrade --no-cache. The web image uses the same GHCR package with web-<version> and web-sha-<commit> tags. CI runs HTTP smoke tests against the patched image and scans both freshly rebuilt publish images before pushing either. Fixable HIGH/CRITICAL findings in either image block publication. Existing public repository volumes, keys and reverse proxy settings are unchanged.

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

publish-test runs offline against local acceptance records. It creates a private snapshot with up to keep_versions previously accepted APKs per configured app, verifies signatures, names, SHA-256 and versionCode again, signs via fdroid update --create-metadata, verifies entry.jar against the test key and validates index-v2 against the accepted APKs. index-v1.jar is also required to exist. The current symlink switches only after success. Older test snapshots are kept until explicit cleanup (see below). No web service is provided yet. Do not mount the test volume root in nginx: it contains the signing key and private metadata. The test fingerprint is NOT the existing production fingerprint. This is not a migration tool.

## Retention and safe cleanup (Alpha.5)

Each application has its own keep_versions setting. The newest accepted versions by numeric Android versionCode are included in the test index; every retained APK is verified again. Older already-accepted versions remain eligible, but a newly downloaded downgrade is still rejected. Identical duplicate versions are deduplicated and conflicting bytes for a versionCode block publication. This does not fetch old releases retrospectively.

After a successful publish-test:

    docker compose run --rm updater prune-test
    docker compose run --rm updater --apply prune-test

The first command previews deletions without deleting files. The second explicitly removes only recognized expired accepted staging directories and obsolete managed test snapshots. The active snapshot and its immediate predecessor are retained; the predecessor is for manual recovery, not an automatic rollback feature. Cleanup is blocked if the current snapshot differs from the current configuration or accepted versions. Quarantined, unverified, duplicate, unrecognized, or operator-modified staging directories are not automatically removed. The signing key and high-water acceptance ledger are not deletion candidates. Snapshots created before Alpha.5 lack the managed manifest and are not automatically removed. No production repository may be mounted for this test-only procedure. Back up the test volumes before applying cleanup.

## Scheduled test updates (Alpha.6)

Initialize the separate test repository and configure independently verified signer pins before enabling scheduling. A cycle discovers, stages and verifies every configured app. If any app fails, no new snapshot is published and cleanup is skipped. Accepted staging records from successful apps are retained for the next cycle. An unchanged recent snapshot is reused only after checking signed entry.jar, index-v2 and retained APK hashes; refresh after 24 hours. An optional --auto-prune applies the guarded Alpha.5 cleanup only after successful publication or validated reuse. Disabled by default.

Run one cycle:

    docker compose run --rm updater cycle-test
    docker compose run --rm updater --auto-prune cycle-test

Run the test scheduler with the override:

    docker compose -f compose.yml -f compose.scheduler.yml up -d
    docker compose logs -f updater
    docker compose exec updater python3 -m updater status

The default interval is 21600 seconds (6 hours), configurable using UPDATE_INTERVAL_SECONDS (300 to 604800). A cycle runs immediately, then waits the interval after completion; failures retry after the shorter of the interval and one hour. No overlapping scheduler cycles on the same state volume. SIGTERM/SIGINT stops the wait immediately and prevents a new cycle; a current bounded transfer or subprocess may finish before exit. Persistent status.json contains last successful cycle time, application results, publication and cleanup outcomes; Docker healthcheck reports unhealthy before the first success, after a failed cycle or when the last success is stale. State is not a public HTTP endpoint. The scheduler does not automatically initialize a repository or enable cleanup. Manual operations should not run concurrently with the scheduler.

## Migration rehearsal (Alpha.7)

See [the offline migration guide](docs/MIGRATION.md). Use a read-only legacy backup and separately mounted original signing credentials. The audit and preview do not alter the live repository. Do not change the production proxy until beta validation.

## Beta.1 integration gate

CI builds a separate test-only image with Debian Android framework resources, generates genuine APKs signed with an ephemeral fixture key, exercises staging, version policy, retention, signed index generation and reuse, and rehearses migration of signed legacy indexes including onboarding files. The integration container runs offline, with a read-only root and no production credentials. The additional Android framework resource package is not included in the published runtime. Unit tests remain in the test target. Beta.1 is an integration checkpoint, not a production cutover release; imported production history, upstream GPG policy compatibility and the live scheduler remain to be implemented.

## Beta.2 migrated preview updates

The migrated public snapshot is a verified signed history; the original read-only backup and a persistent private published-floor.json prevent resetting to older versions. The updater validates both indexes, all published APKs and known onboarding files before discovery. A known older release already in the current inventory is a no-op; an unknown downgrade, same-version replacement, failed signature or failed transfer blocks publication. Existing history is preserved until a genuinely newer APK arrives; retention then applies to that app. New unpinned apps are disabled. The original signing key and URL are reused. Publication switches the public snapshot only after validation. The old migration-prepare command refuses to reset a preview once updates are initialized.

For a **preview only**, after successful migration and Beta.2 CI, use the additional compose.migration.scheduler.yml file with the migration Compose stack:

    docker compose -f compose.migration.yml -f compose.migration.scheduler.yml run --rm updater migration-cycle
    docker compose -f compose.migration.yml -f compose.migration.scheduler.yml --profile preview up -d
    docker compose -f compose.migration.yml -f compose.migration.scheduler.yml exec updater python3 -m updater status

The override enables network access and scheduling; without it the migration stack remains offline. Do not run migration-prepare or a second writer concurrently. Preview snapshots and staging are retained (no automated disk cleanup yet); monitor disk usage. The preview is not a production replacement: upstream GPG verification used by the legacy deployment, audited cleanup, landing page, production cutover and recovery testing remain pending. Do not point the live proxy at the preview.

## Beta.3 upstream signing and vulnerability gate

New or downloaded v2rayNG APKs require a detached OpenPGP signature in addition to the pinned Android signing certificate. Configure the independently trusted **primary** GPG fingerprint (uppercase) in the app's gpg_fingerprint field, and export only the corresponding public key to secrets/migration/upstream/com.v2ray.ang.fdroid.asc. Never trust a new public key merely because it appears in a release. The offline migration audit does not retroactively require detached signatures of old APKs already verified by the original signed repository. Other apps use Android signing unless an explicit GPG fingerprint is configured. Test-only scheduler paths are not production publishing paths.

CI runs real ephemeral GPG signature tests and scans the exact runtime image before publication with a SHA-256-pinned official Trivy release. HIGH/CRITICAL vulnerabilities are reported; fixable HIGH/CRITICAL findings or scanner failure block publishing. Unfixed vulnerabilities are not treated as resolved. No production proxy changes are included.

## Beta.4 repository landing and official Lagrange Reader

The localhost preview now serves a responsive landing page at / and /fdroid/, with a repository connection link, QR code, signed-index-derived app catalog and APK download links. The browser does not independently verify F-Droid signatures: the publisher verifies the signed snapshot before serving it. The page uses local static assets, text-only rendering of index metadata, validated APK paths and a restrictive Content Security Policy. The old public landing design is replaced, not copied.

Lagrange Reader uses the official van-geaux/lagrange-reader universal APK (com.vangeaux.lagrange), not a localization fork. Inspect only that app with the network-enabled preview override:

    docker compose -f compose.migration.yml -f compose.migration.scheduler.yml run --rm updater --app com.vangeaux.lagrange inspect

The output is an observed certificate fingerprint, not a trusted pin. Independently compare it with a trusted official APK (for example one already installed from the official developer). Only then configure signer_sha256 locally. v2rayNG requires its independently trusted GPG public key and primary fingerprint before the preview cycle can publish. Keep the existing apps.example.yml with local pins; do not overwrite it with the example. Download the web directory with the matching compose and nginx files. Do not switch production traffic yet.

## RC.1 deployment and guarded cleanup

See [production rehearsal](docs/DEPLOYMENT.md). Production is an explicit Compose override reusing the validated migration volumes, not a second updater. Keep the existing public URL and certificate. Cleanup is dry-run by default; opt in only after inspecting the plan. It retains the current snapshot, two newest backups and snapshots younger than 48 hours, and removes only complete old staged pairs evidenced by an expired signed snapshot. Unknown downloads, quarantine, private migration work, original backups and keys are retained. The standalone preview remains the default.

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

The updater will preserve upstream APK signatures. Repository signing keys are separate from APK signing keys. Never commit signing keys, credentials, real repository data or downloaded APKs. Do not mount live production repository data in Alpha.7; use a read-only backup. Migration must preserve the existing index signing key, repository URL, APKs and metadata; test a copy before switching containers. No production migration or production cleanup is implemented yet.

## License

A project license has not yet been selected. Do not assume permission to redistribute or modify this project outside the rights granted by GitHub's terms.
