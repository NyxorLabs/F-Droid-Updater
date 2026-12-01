# Alpha.7.1: offline migration rehearsal (not production cutover)

Do not stop the current F-Droid service for this alpha. Work on a consistent backup, not the live mount. The current server remains the rollback target. Do not copy any actual keys or passwords to GitHub, CI, or chat.

## Preparation

1. Record the current repository URL and SHA-256 fingerprint from a trusted F-Droid client or the existing trusted repository configuration. The URL must be the exact signed repo address including /repo (or /fdroid/repo); do not infer it from a hostname.
2. On the host, create a private working directory such as /opt/fdroid-updater. Copy compose.migration.yml, apps.example.yml and nginx/migration.conf from this repository. Make a consistent backup of the old F-Droid data directory (including repo and metadata) into legacy-copy. A brief pause of the old updater may be necessary for a consistent backup; the old web server can keep serving. The backup must not be a symlink to the live data. Preserve any other old data in the backup even if not yet supported.
3. Create secrets/migration. Copy the original index-signing keystore to secrets/migration/repo.keystore; do not generate a replacement. Locally create secrets/migration/migration.json with exactly these five fields: fingerprint, repo_url, alias, store_password, key_password. Fingerprint is 64 lowercase hex characters, no colons. Passwords and alias must correspond to the existing keystore. Keep secrets readable only by the operator and UID 10001 inside the updater. Use a protected copy, not the live keystore.
4. Ensure the container UID 10001 can read the legacy copy and local apps.example.yml. Do not change permissions of the live repository. Never chmod the keys to world-readable.

## Read-only audit

    docker compose -f compose.migration.yml pull
    docker compose -f compose.migration.yml run --rm updater migration-audit

The audit compares the original keystore certificate with the independently supplied fingerprint, verifies the signed v1 index and the signed v2 index when present, checks exact repo URL, all indexed APK SHA-256 hashes, package IDs and version codes, and reports observed APK signer fingerprints. No APK is re-signed. An unindexed APK, unknown app, mixed signer, nonempty APK archive, malformed index or wrong signing certificate blocks migration. Check the observed signer against trusted APKs, then set signer_sha256 in the local app configuration. Leave Lagrange unpinned until independently verified; it is not imported unless it exists in the old signed index.

## Candidate generation and preview

    docker compose -f compose.migration.yml run --rm updater migration-prepare
    docker compose -f compose.migration.yml --profile preview up -d web
    curl -f http://127.0.0.1:8789/repo/entry.jar -o /tmp/fdroid-preview-entry.jar

The candidate is generated offline from copies of legacy APKs and metadata with the existing key. It checks both signed indexes against the legacy APK inventory. All existing versions and their filenames are retained, regardless of keep_versions. Only explicitly allowed public APK/index/image files are exported to a separate read-only Nginx volume; the Nginx container does not mount legacy-copy, private work or signing secrets. The listener is localhost-only. The signed URL is still the original URL; this is a file/index preview, not a second independently configured F-Droid client repository. No production proxy changes are made.

If rebuilding fails, the previous preview remains current. Stop the preview with docker compose -f compose.migration.yml --profile preview down (do not use -v if retaining rehearsal data). The original service is untouched. No automated cutover or production scheduler exists in this release. Import of the old acceptance high-water ledger into the new scheduled updater, retained metadata fidelity and end-to-end testing are required before production. A later cutover must preserve the exact trusted fingerprint, signed address and public access paths. If cutover fails, stop the new writer and restore the old proxy target and old updater, using the untouched old data. Never run two writers against the same repository.

## Legacy onboarding files

Old fdroidserver indexes may contain repo-link.txt and add-repo.png as SHA-256-named generic packages with no Android versionCode. Alpha.7.1 accepts only these two exact names, verifies their signed v1 records, checks their matching signed v2 records when present, and verifies actual file bytes. They are exported after index generation, not included as Android packages in the regenerated indexes. Unknown non-APK records still block migration. The localhost preview supports both /repo/ and /fdroid/repo/. The old landing page is not migrated yet.

## Limits

Only ordinary APK packages in a signed v1 index are supported; v2 is checked when available. Nonempty APK archives, split packages sharing a versionCode, multiple signers and signer rotation require further work. The original source is mounted read-only. Successful mock regression tests do not prove compatibility with the actual old repository. Do not run this on the live data or change fdroid.nyxor.ru until a full rehearsal and beta validation succeed.
