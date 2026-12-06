# Installation — 2.1 single-container architecture

A numeric VERSION in the development branch is not a published release. Use the registry image only after its release is published. For maintainer-only prepublication acceptance of the exact 2.1.0 candidate, see [release procedure](RELEASE.md).

This guide is for a **new managed repository** or upgrades within 2.1. The stable 2.0.0 two-image installation is documented in its [versioned installation guide](https://github.com/NyxorLabs/F-Droid-Updater/blob/v2.0.0/docs/INSTALL.md). Migration of an existing legacy repository into 2.1 managed mode has not been accepted; preserve existing installations and plan any migration separately.

## 1. Requirements

- Linux/amd64, Docker Engine with Compose v2 or TrueNAS SCALE Custom App.
- A persistent writable /data mount; sufficient space for APKs, staging, work and snapshots.
- A public HTTPS URL and trusted TLS reverse proxy; no direct public HTTP administration.
- A nonzero UID/GID with read/write/traverse permissions to the selected storage.
- Independently trusted Android developer signing certificate fingerprints.

## 2. Docker Compose

Download [compose.yaml](../compose.yaml) from the exact published 2.1 release, into a new dedicated directory. Do not mix deployment files from different versions. Check [releases](https://github.com/NyxorLabs/F-Droid-Updater/releases) and successful CI first.

The example uses a named data volume and the image's default UID/GID 10001:10001. Set FDROID_ADMIN_PASSWORD to a unique long password. A literal dollar sign in a Compose value must be escaped as $$ when interpolation applies. Keep the file private.

```bash
docker compose -f compose.yaml config --quiet
docker compose -f compose.yaml pull
docker compose -f compose.yaml up -d
docker compose -f compose.yaml ps
docker compose -f compose.yaml logs --tail=50 updater
```

No separate setup job is needed. The default example bind is 127.0.0.1:18091, suitable for a local reverse proxy. If the proxy is on a different host, bind only to a reachable private interface and restrict the host firewall.

### Runtime environment

| Variable | Default | Purpose |
| --- | --- | --- |
| FDROID_ADMIN_USER | admin | Administrator HTTP Basic username |
| FDROID_ADMIN_PASSWORD | required | 6–128 printable characters, ASCII upper/lowercase, digit, one of !@#$%^&*-_; use a longer unique password |
| FDROID_ADMIN_PORT | empty | Shared /admin/ on 8080, or separate TCP port 1024–65535 other than 8080 |
| GITHUB_TOKEN | empty | Optional GitHub API token, keep private |
| FDROID_DATA_DIR | /data | Absolute persistent data path; leave default for normal deployments |
| FDROID_REPOSITORY_DIR | /data/repository | Optional existing absolute bulk storage directory; leave default unless needed |

Public listener: internal TCP 8080. Repository URL, name, description, update interval (300–604800 seconds, default 21600) and source settings are entered in the web UI, not via legacy setup environment variables.

### Separate admin port

Set FDROID_ADMIN_PORT to 8081 and publish that port only to a trusted interface, for example 127.0.0.1:18092:8081. With Compose, the optional [deploy/examples/isolated-admin.yaml](../deploy/examples/isolated-admin.yaml) supplies this mapping; download it from the same release as the primary Compose file and preserve its relative path. Start with `docker compose -f compose.yaml -f deploy/examples/isolated-admin.yaml up -d`. Alternatively uncomment the private port and set FDROID_ADMIN_PORT in compose.yaml itself. Public port 8080 then returns 404 for /admin and its subpaths; use the private listener for administration. Authentication and CSRF checks still apply. Use HTTPS if accessing it across a network.

## 3. TrueNAS SCALE Custom App

Use the published versioned image ghcr.io/nyxorlabs/f-droid-updater with its explicit release tag. The container command and entrypoint should remain at the image defaults. Do not use privileged mode, a Docker socket mount, host networking, or UID 0.

| Setting | Example |
| --- | --- |
| Image repository | ghcr.io/nyxorlabs/f-droid-updater |
| Image tag | Published 2.1 release tag |
| Custom User | 568:568 (or another writable nonzero UID/GID) |
| Container port | 8080 |
| Host port | 18091 |
| Storage | Host Path /mnt/POOL/F-Droid-Updater/data → /data |
| Optional second mount | Dedicated APK dataset → /data/repository |
| Environment | FDROID_ADMIN_PASSWORD, optional FDROID_ADMIN_USER, GITHUB_TOKEN, FDROID_ADMIN_PORT |

Pre-create a dedicated POSIX dataset and grant the chosen identity access to it. Do not automatically chown unrelated data or use chmod 777. For existing data, stop the application and back it up before changing paths or permissions. TrueNAS Custom App ixVolume ACL reapplication on populated data can fail with "path contains existing data and 'force' was not specified" (truenas/apps #5481, NAS-142117). A dedicated Host Path with already configured permissions avoids repeated ACL application. Do not enable force on a populated dataset blindly. The middleware fix's availability depends on the installed TrueNAS version.

A writable /tmp is required; tmpfs is recommended with a read-only root filesystem. Arbitrary numeric identities are supported by the entrypoint's private NSS files. Do not override that entrypoint. A temporary /tmp data fallback on pristine unmounted installations is only for development tests and is not durable; always mount /data.

## 4. Configure the repository

1. Open /admin/ and authenticate. Set the public HTTPS site URL (for example https://fdroid.example.org), name, description and interval. The managed repository address normally becomes /fdroid/repo. An explicit /repo or /fdroid/repo suffix is also supported. The signing key is retained after initialization. To change the managed public URL, configure the new HTTPS endpoint, edit the address in the admin UI and confirm the change. The worker verifies the current signed snapshot and republishes the same APK inventory with the original key; the old snapshot remains live if preparation fails. The desired address is saved for retry, and status shows the published address. Update F-Droid clients or keep the old domain reachable. Legacy offline migration commands retain their existing URL checks. Upload or reset a repository icon in the admin UI. Accepts static PNG files up to 2 MiB, 16–1024 pixels per side, scaled to at most 512 pixels and stripped of metadata. The configured icon is stored under the persistent config directory and is published in the next verified signed snapshot.
2. Enter a GitHub owner/repository or releases URL. Choose stable only, all releases, pre-release only, or an exact tag. Fixed mode opens release history; other modes discover the selected current release. Namespaced tags such as android/beta/v1.3.0 are supported in all channels and stored verbatim (the entire tag is URL-encoded for requests). The supported tag syntax remains an ASCII subset, at most 128 characters; invalid Git components and pre-encoded URL separators are rejected. Drafts are excluded. Stable follows GitHub's latest semantics; other automatic modes select the first matching published release in GitHub list order within the bounded search.
3. Choose APK variants and version retention, then click Check APKs. The server verifies the selected files and presents package IDs, APK versions, versionCodes, SHA-256 file hashes and observed certificate fingerprints. No source is saved yet. Review the proposed filename filters; edit if needed. Each must match exactly its verified APK among the selected release's APKs. Standard version/prerelease tokens are generalized while variant suffixes are kept literal. Unknown conventions use exact filenames with a warning in automatic channels; future release naming is not guaranteed. Rediscovery must not introduce overlapping existing variant slots. Obtain each expected Android certificate SHA-256 independently from a trusted source, enter it and explicitly confirm. A mismatch, expired review or changed form parameters cannot save the inspected source. Same-version APK substitution and automatic signer changes are prohibited.
4. Save the source and trigger the update check. For configured/policy-required detached GPG verification, provide an independently trusted primary fingerprint and its public key at /data/bootstrap/upstream/<application-id>.asc, accessible to the runtime user. Browser GPG key import is not implemented. Do not automatically trust a key from the release being verified.
5. Verify the publication status, open the public page, and check the repository fingerprint independently. Add the repository to F-Droid by link or QR code and refresh the index. Install or update an app through the client.

Changing the channel does not bypass signing/rollback checks or backfill unknown older APKs. The retained version count applies independently to configured variants. Unsupported XML icons are optional metadata and do not require changing the APK.

## 5. Backup, upgrade and recovery

Stop the managed container before a consistent backup. Back up the complete /data tree, any separate bulk mount and deployment configuration, including private signing material, settings, publication floor, baseline, staging and public snapshots. Protect backups from unauthorized access. Independently record the repository fingerprint and latest published versions. Do not share private key files or passwords in diagnostic logs.

Before a version upgrade, compare the current image tag with the release, verify successful CI/publication, record the signing fingerprint and APK hashes, and preserve storage mounts and UID/GID. Replace only the versioned image and start the application. Check the original fingerprint, unchanged APK hashes for unchanged versions, settings, source inventory, successful update and client refresh. An ordinary upgrade does not need a fresh key or migration.

Never run docker compose down -v or delete an initialized dataset to fix startup. Do not run legacy migration/setup commands against managed storage. Do not blindly roll back to an older public index or restore only part of the signing state. If recovery is required, stop writers and restore a verified consistent backup at or above the independently recorded publication floor. A complete internally consistent older backup cannot prove freshness by itself.

The health endpoint /health checks HTTP service availability, not all APK/index integrity. Review administration status and container logs for publication failures; the previous signed snapshot should remain available. See [security review](SECURITY-REVIEW.md).

### Managing individual APK variants (managed web repository)

Open Source settings → Manage APK variants. Each filter has a permanent one-based slot number. Edit its filename filter without changing the slot or signer, pause downloads while keeping the published APKs, or explicitly remove that variant from the next successful signed index. Restore re-enables downloads subject to the original slot's versionCode and SHA-256 floor. It does not retrieve a deleted historical APK if upstream no longer supplies an eligible version. Adding a new variant uses the existing inspected APK wizard and appends a slot; removed slots remain reserved, with a maximum of eight slots per package. A paused or removed parent source takes precedence. Existing configurations without variant state fields default to all variants enabled. No reordering, data migration or reset of publication history is performed. These controls are for the managed web repository, not the legacy CLI preview workflows. 

### Independent source updates

A source (all variants of one Android package) is transactional: any selection, download or APK verification error discards all candidate changes for that package and retains its previous authenticated inventory, including version history. Other successfully verified sources may publish in a single fully verified, signed snapshot. A partial cycle is reported separately from success and retried within five minutes; the last fully successful cycle timestamp is not advanced. If all usable sources fail, the previous snapshot is retained. If a partial cycle has no inventory changes, it does not create another snapshot. Local staging write failures, repository integrity, signing, storage and unexpected errors still abort publication. The existing managed repository is verified before processing sources. These changes apply to managed web mode only.

### Administration authentication limits

The managed administration uses HTTP Basic authentication over trusted HTTPS. Before checking credentials it enforces a process-local failure budget of 20 failed credential submissions per transport peer per 60 seconds and 200 across all peers per 60 seconds. Missing Authorization headers receive the normal 401 challenge without consuming a guess. Excess submissions receive HTTP 429 with Retry-After; rejected submissions cannot extend the window, and successful requests do not reset other users' failure counters. Forwarded client IP headers are not used by the application. Behind a reverse proxy, all clients sharing its transport address share the peer budget; even correct credentials can receive a temporary 429. Sustained attacks can repeatedly exhaust the budget. Restrict administrative access to a trusted LAN/VPN or separate private listener and configure proxy-side rate limits using trusted client IPs; the application limiter is not a substitute for these measures. No new proxy trust setting or persistent lockout database is introduced. Use a unique long random administrative password.

### APK tool environment

APK signature and metadata inspection use an allowlisted child environment and a private temporary HOME/working directory. The system tool path is /usr/bin:/bin in the supported Debian image; arbitrary parent PATH, Java/Python option variables and service secrets are not propagated. Repository commands and GPG use the same environment builder and only explicitly required signing passwords are passed to key operations. Synthetic NSS identity variables remain available for arbitrary non-root UID/GID. This is environment and descriptor hygiene, not a filesystem or network sandbox: the existing single-container runtime still shares a UID and storage privilege boundary with fdroidserver and Android parsers. Keep the existing container restrictions and trusted host/storage model.

### Administration navigation and language

Use the links at the top of the administration page to jump to status, settings or applications and sources. The discovery wizard precedes the configured source list, so adding an application does not require scrolling past existing sources. Russian and English UI labels and common diagnostics are localized; package IDs, filenames, tags and user-provided descriptions are preserved verbatim. Unknown technical diagnostics remain available for troubleshooting. Narrow-screen layout and long APK names have targeted responsive styling; browser and device acceptance should be repeated when upgrading to a new tested image.

### Filename filter resource budget and source settings

Filename matching uses Python regular expressions with a separate worker per pattern/batch. The worker has a two-second wall-clock timeout, Linux CPU and 128 MiB address-space limits, and accepts at most 1000 names of at most 1024 characters each (the discovery picker still has its existing 100-APK limit). Exceeding a budget rejects matching for that source or discovery operation; a failed managed source retains its previous authenticated inventory while healthy sources can publish. Existing filters remain in their permanent slots; no syntax migration is required. Edit an existing filter only in Manage APK variants. General source settings omit the filter and preserve its current stored value. Older form clients may still submit the primary filter for compatibility. The repository description is one operator-supplied text shared across languages, not a translated interface string.

The standard TrueNAS form may not expose read-only rootfs, cap_drop or no-new-privileges. These are recommended deployment controls, not prerequisites for starting the app. Do not mark the persistent /data mount read-only to compensate. Keep admin on a restricted separate listener when possible, prohibit direct internet access to that listener, and use HTTPS for credentials crossing an untrusted network.
