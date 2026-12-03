# Fresh installation (RC.2 compatibility procedure)

For new installations from RC.3, prefer [the simplified installation guide](INSTALL.md). This older multi-file procedure remains supported.

This is an alternative bootstrap installation path for an entirely new repository. Do not execute it in an existing migration directory. It uses a separate bootstrap, then the existing signed snapshot engine. The original APK files are not re-signed.

1. Copy the matching release files (apps.example.yml, compose.bootstrap.yml, compose.migration.yml, compose.fresh.yml, compose.migration.scheduler.yml, compose.production.yml, nginx/ and web/) into a new directory. Edit the local apps.example.yml to contain only desired GitHub applications. Independently verify each Android signer fingerprint; all initial apps require a pin. Configure required GPG primary fingerprints and public keys in fresh-data/upstream/<application-id>.asc. The v2rayNG F-Droid package requires GPG.
2. As root, create a private directory writable by container UID 10001:

       install -d -m 0700 -o 10001 -g 10001 fresh-data
       install -d -m 0700 -o 10001 -g 10001 fresh-data/upstream

   The local configuration and trusted public keys must be readable by UID 10001. Do not copy private upstream keys. Select your real HTTPS origin, ending exactly in /repo or /fdroid/repo. Use a unique repository domain or path, not an existing repository address.

3. Bootstrap, using the published matching image:

       docker compose -f compose.bootstrap.yml pull
       docker compose -f compose.bootstrap.yml run --rm --no-deps updater --repo-url https://fdroid.example.org/fdroid/repo --repo-name "My F-Droid" fresh-init

   The new private signing key and signed baseline are created together in fresh-data/initialized. Back up this directory securely immediately. The command prints the public connection URL and fingerprint, not passwords. It refuses to overwrite an existing initialization. If interrupted and a .fresh-* directory remains, inspect it privately before retrying; never delete an initialized key to retry. The bootstrap does not serve any HTTP traffic. Connection uses the printed URL. From RC.2.1, the public snapshot also includes a generated link and QR code. Existing RC.2 fresh installations can upgrade without reinitializing: run a successful migration-cycle with RC.2.1, then migration-check should report onboarding: generated.

4. Prepare the isolated public snapshot and validate one cycle (never use the existing production project name):

       docker compose -p fdroid-fresh -f compose.migration.yml -f compose.fresh.yml run --rm --no-deps updater migration-prepare
       docker compose -p fdroid-fresh -f compose.migration.yml -f compose.fresh.yml -f compose.migration.scheduler.yml run --rm --no-deps updater migration-cycle
       docker compose -p fdroid-fresh -f compose.migration.yml -f compose.fresh.yml run --rm --no-deps updater migration-check

5. For a local preview add --profile preview and start only web with the base and fresh files. For production use both scheduler and production overrides as described in DEPLOYMENT.md, set FDROID_BIND_ADDRESS and FDROID_PORT, and configure the TLS reverse proxy for the new URL. Always use -p fdroid-fresh (or another unique project) and include compose.fresh.yml. Verify the signed fingerprint with an F-Droid client using the printed connection URL before starting the scheduler. Do not expose the bootstrap directory, staging, or signing secrets to the web server.

Keep the generated baseline, signing material, application configuration and named volumes backed up. The generated baseline remains read-only in the update service. Initial retention starts with one verified release per application; future releases accumulate according to keep_versions. No automatic trust of signers, key rotation or same-version replacement.


## Branding (RC.2.2)

Before fresh-init, optionally place a static PNG (16–1024 pixels per side, maximum 2 MiB) at fresh-data/repo-icon.png, readable by UID 10001. Add `--repo-icon /bootstrap/repo-icon.png --repo-description "Your repository description"` before fresh-init. The existing --repo-name sets the signed name. Omit icon and description for defaults. The icon is decoded and re-encoded as PNG before signing. These options are for first initialization only; never reset an existing key to change branding.

The web interface reads repository name, owner-provided description and icon from index-v2.json; it does not independently verify the index signature in the browser. F-Droid clients still verify signed indexes. The landing page selects Russian or English based on browser language or ?lang=ru / ?lang=en. User-supplied descriptions are displayed as text, not HTML.


## Changing existing branding (RC.2.3)

Do not run fresh-init again. For a fresh installation, add a local JSON file at fresh-data/initialized/secrets/branding.json. For a migrated installation, use secrets/migration/branding.json (or the corresponding host directory mounted at /migration-secrets).

Example:

    {
      "name": "My F-Droid",
      "description": "Original developer-signed Android APKs.",
      "icon": "repo-icon.png"
    }

Both name and description are required (1–100 and 1–1000 characters respectively). The icon is optional; when omitted, the baseline icon is used. If supplied, the only accepted filename is repo-icon.png in the same private directory. Use a static PNG, 16–1024 pixels per side, maximum 2 MiB. Keep files readable by UID 10001, and replace configuration files atomically while the scheduler is stopped. Never change migration.json, the repository URL or the signing key to edit branding.

Run the usual migration-cycle, or let the scheduler apply the change. All configured upstream applications must pass the normal checks before publication. A successful branding change publishes a new snapshot even when APKs are unchanged. Subsequent unchanged cycles reuse it. Invalid branding prevents publication and leaves the existing public snapshot active. Keep branding.json for persistent overrides; removing it allows the baseline branding policy to take effect on a subsequent normal index refresh (not necessarily immediately). Include these files in backups. This release adds configuration-file editing, not a web administration UI.

## Browser favicon (RC.3.3)

The web page initially uses a packaged generic SVG icon. After the configured repository PNG loads successfully, the page uses the same validated local PNG as the browser favicon. The icon SHA-256 from the index is included in the URL to invalidate stale browser caches. Transparent PNGs retain their alpha channel. No separate favicon file or web server customization is needed. The conventional /favicon.ico endpoint redirects to /fdroid/repo/icons/icon.png when present, otherwise to the packaged generic SVG; the page itself supports the localized icon paths declared in the index. The endpoint is a redirect, not a generated ICO file. If the repository icon is unavailable, the page retains its generic favicon. The web page does not independently verify F-Droid index signatures.
