# Installation

This guide describes the published 2.0.0 release. The 2.1 development version adds a separate TrueNAS Custom App example (`compose.truenas.yml`) with automatic one-time initialization. It is not yet a published candidate. Existing repositories continue to use their version-specific upgrade instructions.

For a completely new repository on a Docker Compose v2 host. The original signed APKs are mirrored without re-signing. An existing repository with a trusted key must use the migration guide instead; never initialize its storage with this procedure.

## 1. Configure

Create a dedicated directory (for example /opt/fdroid-fresh). Copy compose.install.yml as compose.yml, apps.example.yml and install.env.example from the same release. Copy install.env.example to .env and edit it. Use a unique COMPOSE_PROJECT_NAME that has never been used for another repository. Choose the real public HTTPS repository URL ending in /repo or /fdroid/repo, a private bind address reachable by your TLS reverse proxy, and the port, name, description and interval. The default listener is localhost, not the public internet.

Edit apps.example.yml to list the required GitHub applications. Every initial APK must have an independently verified signer_sha256 pin. Example pins are deliberately null. For an app requiring detached GPG verification, provide its independently trusted primary fingerprint and public key. Do not fetch a signing key from the release being verified and trust it automatically.

Create the following directory as root from the installation directory:

    install -d -o 10001 -g 10001 -m 0700 fresh-data fresh-data/upstream
    chmod 600 .env
    chmod 644 apps.example.yml

Place trusted GPG public keys at fresh-data/upstream/<application-id>.asc, readable by UID 10001. The v2rayNG F-Droid package requires GPG. Optionally add fresh-data/repo-icon.png (static PNG, 16–1024 pixels per side, up to 2 MiB), readable by UID 10001. The setup command automatically uses this icon if present. Do not put secret tokens or passwords in apps.example.yml.

## 2. Install once

    docker compose pull
    docker compose run --rm setup

The setup service is excluded from normal startup. Run it explicitly, never enable its profile globally or start the updater concurrently. It checks that its four named volumes are empty, verifies releases, creates a new signing identity and baseline in fresh-data/initialized, prepares the signed public repository, performs a verified update cycle and checks the floor. Success prints status=installed and a connection URL with fingerprint. Back up the entire initialized directory, configuration and named volumes securely before starting normal services.

If setup fails after generating a key, do not delete the key or run setup again. Preserve all data. Inspect the failed phase and status with docker compose run --rm --no-deps updater status if the baseline exists. If preparation failed before publication, recover using migration-prepare only after verifying that no current snapshot/floor exists and no writer is running. If the current snapshot was prepared, use migration-cycle followed by migration-check. Never reprepare an initialized publication floor. The setup operation is not an automatic recovery or migration tool.

## 3. Start

After successful setup:

    docker compose up -d
    docker compose ps
    docker compose logs --tail=50 updater
    docker compose exec updater python3 -m updater status

The updater starts an immediate cycle, then waits the configured interval. The web service is independent of upstream availability and serves the last published snapshot. Its healthcheck only confirms HTTP availability of entry.jar, not cryptographic integrity. Configure your reverse proxy to terminate TLS for the chosen repository URL and forward to the private HTTP port. Verify the signed fingerprint independently and add the repository in F-Droid. A local HTTP test is not a substitute for testing the HTTPS client connection.

## 4. Operate and update

Stop the updater before manual maintenance, backup or changes to configuration:

    docker compose stop updater
    docker compose run --rm --no-deps updater migration-check
    docker compose run --rm --no-deps updater migration-prune

The cleanup command is a dry run. Apply only after reviewing the plan with --apply migration-prune. Optional scheduled cleanup is enabled by adding --auto-prune before migration-serve in the updater command. Resume with docker compose up -d. For branding changes see FRESH-INSTALL.md.

For an image upgrade, back up configuration and all data, change the two version tags to the desired release (including setup), pull and recreate services after an offline integrity check. Do not run setup again. Web assets and Nginx routing are now included in the web image; no separate web directory is needed.

Never use docker compose down -v for an existing repository, as that deletes managed history and state. The original key, baseline, application pins and volumes are all required for recovery. Keep the installation directory private; do not mount it into the web container.

## Publication floor (RC.3.1)

Initial preparation now saves the trusted publication floor before switching the first public snapshot. The updater refuses to regenerate a missing floor, or prepare over an existing current pointer. If the floor is missing, stop the updater and recover it from a verified backup with independent evidence of the latest published versions. Never delete the floor to retry installation. If initial preparation was interrupted between writing the floor and switching the pointer, preserve all files and investigate manually rather than resetting the signing identity. Existing healthy installations with a valid floor can upgrade without setup.

## TrueNAS Apps (2.1 development target)

Test fresh deployments as a TrueNAS Custom App before submitting an application to the Community catalog. The normal install flow must not depend on host shell commands, a preexisting repository or a manually prepared apps.yml. Start the management UI with empty persistent storage, require authenticated initial configuration and initialize the signing identity only when the first repository configuration is ready. A healthy unconfigured management service and a published, usable F-Droid repository are distinct states.

Support catalog-managed ixVolumes and user-selected Host Paths, configurable ports, a documented non-root updater UID/GID, and restart/upgrade without replacing keys or data. Keep signing keys and writable configuration outside the public web mount. No Docker socket, host management API or privileged runtime is needed. Publish a versioned GHCR image and document required settings and storage permissions.

The alpha.3 Compose example starts an authenticated single-container management and public-web preview on an empty named volume. Set FDROID_ADMIN_PASSWORD to a unique 12–128 character password in the app configuration, change the private host bind address as required, use HTTPS via a trusted reverse proxy, restrict /admin/ to your trusted management network at that proxy, and open /admin/. The preview uses HTTP Basic authentication; do not enter credentials over unencrypted HTTP. The initial page saves repository URL, name, description and update interval. Its healthcheck reports management availability, not repository publication. Initial GitHub sources can now be added, edited and removed from the admin UI before repository initialization. Set the GitHub repository, Android package ID, APK filename filter, version retention and independently verified signer fingerprint. GPG public-key import, changes to published sources, the managed scheduler and candidate publication remain pending. By default `/data/repository` is a directory inside the application volume. To use separate bulk storage, mount a dedicated POSIX dataset at `/data/repository` (or mount it elsewhere and set `FDROID_REPOSITORY_DIR` to that existing absolute directory). Both locations must be writable by UID/GID 10001. The new layout prepares public, staging, work and baseline subdirectories; the managed fresh-install path must be adapted before downloading any APKs. In particular, do not claim that the old standalone `serve` command keeps its bootstrap APKs outside `/data`. Configure storage before initialization; changing the mount over an existing directory hides its contents. Back up application data and repository storage together. The separate alpha.1 serve entrypoint remains available for explicitly configured installations. The current development image serves both public and management routes on port 8080; old two-image deployments remain available from the 2.0.0 tag. It is not a ready-to-submit catalog definition. Once these work and a fresh installation and update have passed on TrueNAS, prepare the catalog metadata, questions, Compose template, basic test values, icon and screenshots in the TrueNAS Apps contribution repository. Use its port validation and test tooling; do not commit generated catalog output here. See [TrueNAS contribution guide](https://github.com/truenas/apps/blob/master/CONTRIBUTIONS.md).

### Development: GitHub release picker (alpha.6)

In the current development UI, enter a public GitHub repository URL, select APKs from its latest stable release and add the source. The selected APK is downloaded to the private repository workspace for inspection, not published. Its Android package and verified signing certificate are saved automatically (trust on first use), and a conservative filename rule is inferred. Manual filters and certificate pins remain available under Advanced. GPG is optional for all new sources; an explicitly configured GPG fingerprint continues to require signature verification and a trusted key. The current scheduler supports only one APK variant per package; distinct packages may be selected together. Automatic publication remains pending.

### Development: managed scheduler (alpha.7)

After saving settings and adding sources, click Start automatic updates in /admin/. This persists activation and starts the first cycle. Further cycles run at the configured interval, including after restart; Check updates now requests a cycle. The page shows the current status and per-source errors. Refresh to see changes. Signing credentials and publication floor stay in application data; APKs, temporary build files and public snapshots stay on repository storage. No migration or preexisting baseline is needed. A failed cycle preserves the last published snapshot. Source changes after activation, multiple APK variants per package and automatic pruning of old snapshots remain pending. Do not expose this development image publicly or use it for the old production repository.

### Development: live source management (alpha.8)

After activation, sources can be added, edited, paused or resumed without resetting the repository. Paused sources retain their published APKs. The package ID and Android signer pin of an existing source cannot be changed; the repository URL remains fixed. Name, description, interval and retention are editable. New settings request an update cycle; an in-progress cycle uses its initial configuration and the next cycle picks up the changes. Permanent deletion of published packages and multiple variants remain pending.

### Development: APK variants (alpha.9)

Select multiple APKs in the GitHub release picker. Variants of one Android package must share the verified certificate and have distinct Android versionCodes; the compatible F-Droid index rejects different APKs with the same package, signer and versionCode. Retention and downgrade checks are independent for each selected filename filter. To extend an existing source, use the picker again; new filters are appended without moving existing slots. Individual variant deletion and same-versionCode variants are not supported. The prior single-variant settings and publication names remain compatible.

### Development: isolated administration (alpha.10)

By default, leave FDROID_ADMIN_PORT empty and use /admin/ on the public listener (container port 8080). To isolate administration, set FDROID_ADMIN_PORT to a distinct nonprivileged port (e.g. 8081) and publish it independently. With Compose use:

    docker compose -f compose.truenas.yml -f compose.admin.yml up -d

Set a unique admin password in the base configuration first. The overlay binds host port 18092 to loopback by default; FDROID_ADMIN_BIND_ADDRESS and FDROID_ADMIN_HOST_PORT can override the host mapping. For TrueNAS Custom App YAML, copy the optional environment and port mapping into compose.truenas.yml. To access from another machine, bind to the server's private LAN address and restrict the port with network controls, or use a private HTTPS reverse proxy/VPN. The public listener must not proxy to the administrative port. Changing the port requires a container restart but preserves configuration, signing identity and APK storage. The admin-only listener redirects / to /admin/ and never serves APKs. The public listener returns 404 for /admin and every /admin/ subpath in isolated mode. The official catalog network options and TrueNAS acceptance remain pending.

### Development: removal and cleanup (alpha.11)

Remove from repository requires confirmation and excludes all variants on the next successful signed publication. Removed sources remain as small configuration records, preserving signer pins and version floors. Restore application downloads again without resetting trust. Pausing differs from removal: it leaves APKs published. After successful cycles, cleanup retains the current snapshot, newest preceding snapshot and all snapshots younger than 24 hours. Open file handles remain readable; a subsequent request for an obsolete APK can return 404 after publication changes. Unknown directories are not removed. Temporary cycle downloads are normally removed at cycle exit; crash-left workspace cleanup and individual variant deletion remain pending.

### Development: versioned images (alpha.12)

The main CI attempts publication on a new alpha/beta/rc VERSION after all tests and image scans pass. It creates a prerelease with exact source materials before uploading the tested image to GHCR. Use an explicit version tag, not latest. A manual workflow dispatch with publish_candidate enabled can retry an unpublished candidate; rerun failed jobs to retain the same tested image. Verify publication success before deploying the example Compose file. The current build targets amd64.

### Development: administrator localization and password policy (alpha.12.2)

The administration page supports Russian and English. Choose a language in the header; the browser preference is used initially and the selection is stored in a browser cookie. Common errors are translated; unrecognized technical details remain visible. Set FDROID_ADMIN_PASSWORD to 6–128 printable characters, including an ASCII uppercase letter, lowercase letter, digit and at least one of !@#$%^&*-_. Use a long unique password, preferably 12 or more characters. Existing passwords that do not meet the new policy must be changed before updating the container. In Compose YAML, escape a literal dollar sign as $$ when interpolation applies. Existing data and signing keys need no migration.

### Development: simplified server URL (alpha.12.4)

In administration, enter the public HTTPS site address, for example `https://fdroid.example.org`. The application automatically uses `https://fdroid.example.org/fdroid/repo` for the signed repository and its connection helpers. Existing explicit `/repo` and `/fdroid/repo` URLs remain supported. The form shows the derived address; existing repository URL and signing identity remain locked after activation. Reverse proxy, DNS and TLS configuration are still required. Other URL paths, credentials, query strings, fragments and nonstandard ports are not supported.

### TrueNAS UID/GID and storage (alpha.12.6)

The image defaults to 10001:10001 to preserve existing deployments. TrueNAS Custom App can instead use Custom User 568:568. The image includes that non-root account; mount /data (ixVolume or Host Path) and optionally /data/repository. Grant the selected UID/GID read, write and traverse access to the mounted directories and existing application files. A fresh root-owned dataset may require configuring the TrueNAS ACL or assigning ownership on the dedicated dataset before startup. Do not mount over existing container data without backing it up. For a populated volume, stop and back up the application before changing ownership; never change ownership of unrelated datasets. No root runtime, automatic chown or world-writable key directories are required. Startup reports the failing path and effective UID/GID; warnings flag missing detected persistent mounts. A mount warning is advisory, not proof that storage is durable.

### Arbitrary non-root UID/GID (alpha.12.7)

Use the Docker `user` setting or TrueNAS Custom User to choose nonzero numeric UID/GID, including 568:3000, 1000:1000 or IDs not in the image's passwd/group files. The default remains 10001:10001. The entrypoint generates private NSS files under /tmp when needed; no root, system account edits or automatic chown. Keep /tmp writable (tmpfs is recommended for a read-only root filesystem). Grant the selected identity access to all persistent mounts and existing data. The entrypoint is required for unknown numeric identities; do not override it with a direct CLI command. For development tests only, when the image's pristine, unmounted default /data cannot be written, the web service uses a private /tmp/fdroid-updater-data-UID-GID directory. It is not persistent across container replacement, and with tmpfs it is not persistent across restart either. A mounted, explicit or populated data directory is never silently replaced. Always mount /data for actual use; no change to the persistent settings layout or signing key. Changing UID on an existing dataset requires a coordinated backup and permission/ownership adjustment before restart. Legacy standalone CLI commands still need their specified writable paths.

### GitHub release history and channels (alpha.13)

Add a GitHub repository or its /releases URL and choose the update channel before searching for APKs. Stable, stable plus pre-releases, and pre-release-only show APKs from the current release selected by the update engine. Only the fixed-release option opens the release history (20 entries per page) to pin an exact tag. Existing sources default to stable and can change channel in source settings. The stable channel retains GitHub's /releases/latest semantics; other automatic channels use the first matching published release in GitHub list order, checking at most 20 pages per cycle. Drafts are excluded. Changing channel/tag does not bypass signing or anti-rollback checks, and does not backfill unknown older APKs into a repository that has already published newer versions. The retention count still applies to verified versions; adding older historical releases alongside current APKs is a separate operation not implemented here.
