# Changelog

## 2.2.0-alpha.6 (development prerelease)

- ICON-002: support bounded clamped linear-gradient VectorDrawable colors in the confined icon worker (BookFetch Android 1.1.0 uses these). Resolve compiled XML gradient resources, including AAPT2-generated dollar-prefixed names, and support explicit ordered stops or start/center/end colors using the existing Cairo library. Reject unsupported color types, tile modes, excessive stops and coordinates; retain syscall, memory, ZIP and timeout bounds.
- Increment the managed icon schema to regenerate already-published icons once from retained APKs, without replacing APK bytes or signing credentials. Extend signed integration coverage to a compiled gradient fixture, pixel assertions, signed HTTP publication and schema upgrade without network.
- Actual BookFetch APK acceptance and complete CI remain pending; no new runtime packages.

## 2.2.0-alpha.5.1 (development prerelease)

- SIZE-007: separate authenticated release metadata validation from anonymous source download checks. Avoid the anonymous GitHub REST API that returned HTTP 403 on two alpha.5 publication attempts; verify public repository, exact tag, image/revision, asset digests, anonymous SHA256SUMS and anonymous availability/total size of every source asset. Fail closed if any check fails.
- Require the Trivy JSON OS package inventory to preserve the original Debian source names and versions of apksigner, androguard, fdroidserver, the OpenJDK tool package and JRE, independently comparing them to the tested image's dpkg inventory. Existing vulnerability thresholds are unchanged.
- Alpha.5 passed all automated tests: 666,533,177 bytes, 261 packages, 145 HIGH and 8 CRITICAL unfixed findings. No application or runtime package changes in alpha.5.1. Complete CI, publication and physical acceptance remain pending.

## 2.2.0-alpha.5 (development prerelease)

- SIZE-006: exclude only the two Unicode bidirectional conformance-test datasets at installation using explicit dpkg path-exclude rules. Retain the package, Unicode runtime tables, copyright, source collection and security inventory. The baseline audit measured 14,840,598 bytes for these files.
- Require the excluded files to be absent and UnicodeData.txt and copyright to be present; check Unicode and FontTools path parsing in the isolated runtime, retaining all existing integration and publication gates.
- Retain Git, Perl, SymPy, language tables, APK parser and cryptographic dependencies; further dependency surgery is deferred pending stronger evidence. Exact size and CI pending.

## 2.2.0-alpha.4.1 (development prerelease)

- SIZE-005: include the original matching OpenJDK `jar` launcher alongside `jarsigner` in the tracked runtime package, now with local version suffix +nyxor2. fdroidserver 2.4.2 invokes `jar cf` to create the legacy index archive before signing (index.py). Alpha.4 passed unit tests but failed real index publication. Its logs redact subprocess output; the missing required launcher was independently identified from the upstream source.
- Require `jar --version` in the build and create/list a fixture JAR in the read-only runtime CI check. Preserve all real signed integration tests, exact source accounting, copyright, and absence of javac. Reverify before publication.

## 2.2.0-alpha.4 (development prerelease)

- SIZE-005: compile VerifyIndex in a separate Java builder. Keep the official Debian JRE and original jarsigner launcher, packaged with an exact matching JRE dependency and original OpenJDK source identity. Exclude full JDK and javac from the runtime.
- Specialize fdroidserver's Java dependency for repository signing, preserving its original payload and source identity. Standalone Android app build commands are outside the Updater runtime scope.
- Keep existing signed integration, HTTP, security and source-publication gates. Require package-manager consistency, original source metadata, functional signing tools and no runtime compiler. Compatibility and measured savings pending CI.

## 2.2.0-alpha.3.1 (development prerelease)

- SIZE-004: provide a bounded writable tmpfs for Androguard's tempfile initialization during the read-only, network-isolated runtime dependency check. Keep all existing assertions, signature tests and package gates. No application or runtime package changes.
- Alpha.3 measured 777,611,017 bytes and 262 installed packages; all unit, web and signed integration tests passed, but the missing test tmpfs prevented remaining verification and publication.

## 2.2.0-alpha.3 (development prerelease)

- SIZE-004: experiment with a parser-only dependency profile for the authenticated Debian Androguard 3.4.0 alpha package. Exclude IPython, Matplotlib, NetworkX and Pydot, which implement interactive/reverse-engineering and graph features outside the Updater's supported APK metadata/resource path. Preserve the entire original package payload, notices, parser and exact Debian source version.
- Require the original dependency list to match before repackaging, check package-manager consistency, verify parser imports, and require the four excluded packages to be absent in the final runtime. All existing signed APK, index and icon integration gates remain active.
- Standalone Androguard analysis CLI features are not supported in this specialized image. Runtime compatibility, size savings, security scanner source-version coverage and physical acceptance remain to be verified.

## 2.2.0-alpha.2 (development prerelease)

- SIZE-003B: repack the authenticated Debian APKSigner binary with a headless-compatible Java dependency (Debian bug #1152845). Keep its original payload byte-identical, preserve exact Debian source identity, and use a distinct local binary version suffix. Retain all signature checks and versioned corresponding-source publication.
- Assert that full JRE, GTK and major Mesa/LLVM dependencies are absent, check dpkg/APT consistency, and record exact image size and package count. This is an experimental packaging change; CI and physical acceptance remain required.

## 2.2.0-alpha.1.1 (development prerelease)

- Correct shell quoting of dpkg-query format variables in the new runtime footprint measurement. No runtime dependency or functional change from alpha.1.

## 2.2.0-alpha.1 (development prerelease)

- SIZE-003A: prefer Debian's supported python3-munkres alternative to python3-scipy for FontTools. Install the alternative before resolving runtime packages and fail the build if SciPy is installed. Preserve all runtime functionality and package/source accounting.
- Record runtime image size, installed package count, and package inventory in CI, against the measured 2.1.1-rc.2.1 baseline (1,373,347,880 bytes, 436 installed packages). Keep existing signature, icon, HTTP, security, and license gates.
- This is an experimental optimization, not a stable release. Actual savings and compatibility require verification.

## 2.1.1-rc.2.1 (release candidate)

- Correct RGBA resize regression test for Pillow premultiplied-alpha rounding while still checking transparency and color; return a controlled error if persisted settings are invalid during icon upload.

## 2.1.1-rc.2 (release candidate)

- REPO-ICON-001: authenticated repository icon preview, PNG upload and default reset. Validate and sanitize PNGs, persist the configured icon atomically, regenerate the signed index offline, retain the previous snapshot on failure.
- Add administration and signed integration regression tests. Existing signing keys, APKs and settings remain unchanged.

## 2.1.1-rc.1 (release candidate)

- REPO-URL-001: allow confirmed public URL changes in the managed admin UI, preserving the original signing key, APK inventory and version floor. Republish signed indexes and onboarding files without fetching APKs, retain the previous snapshot on preparation failure, and report the published address.
- Keep bootstrap signing credentials unchanged; authenticate the current URL using the signed snapshot before any change. Legacy offline migration commands are unchanged.
- Add admin and real signed integration regression coverage. RC.1 is intended for TrueNAS and Android acceptance through GHCR. Stable publication remains separate from verification.

## 2.1.0 (stable)

- Single-container managed F-Droid repository for Linux/amd64, non-root runtime, persistent storage, optional private administration listener, bilingual UI and signed atomic publication.
- GitHub stable/all/prerelease/fixed channels, explicit certificate confirmation, version and signer pinning, independent APK variant histories and source-level failure isolation.
- Compact catalog with APK-derived icons, QR onboarding, configurable bounded filename filters and source management.
- Simplified installation files and bilingual user documentation; legacy deployment files remain available in v2.0.0.
- Corresponding source archives, installed notices and security report are published in technical sources-vVERSION prereleases in the same repository, with public version-specific links and SHA256 validation before binary publication. Earlier release assets remain unchanged.
- Exact final candidate scan and real TrueNAS/Android acceptance remain required before separate stable publication approval. Registry tag 2.1.0 and latest are not published or promoted by a verification build.

## 2.1.0-rc.6.1.1 (release candidate)

- Fix the signed integration test's duplicate function-local select_asset import, which shadowed the module-level import and caused UnboundLocalError before the new bounded-filter scenario could run.
- RC.6.1 CI passed 171 unit tests and 8 web tests but stopped at the first signed integration run; no image was published. Runtime behavior, resource limits and test assertions are unchanged. Repeat all CI gates before acceptance.

## 2.1.0-rc.6.1 (release candidate)

- SEC-005 / final audit F-03: bound filename regex matching in selection, discovery review and existing-variant overlap checks using a short-lived worker with timeout and resource limits; translate failures to source or form errors.
- UI-002 / F-06: remove duplicate primary filter editor from existing source settings. Preserve the current filter when saving general settings; retain compatibility with older forms.
- DOCS-002 / F-02 and F-05: document single-writer registry requirements and shared operator-supplied repository descriptions; add explanatory UI text.
- Add regression coverage for pathological regex, subsequent healthy matching, mixed signed-source publication, and settings save without filter. Final risk decision, private admin and exact stable/Android acceptance remain pending.

## 2.1.0-rc.6 (release candidate)

- Record the RC.5.1 CI, dependency and corresponding-source publication review. Preserve the existing license and dependency scan gate; outstanding findings require explicit review before stable.
- Publish the tested image's machine-readable HIGH/CRITICAL scan report with versioned release materials.
- Prepare an explicit two-phase stable publication workflow: stable builds export tested artifacts without publishing; manual promotion validates a successful same-revision run, checksums and the approved image ID, then publishes the exact image and source materials without rebuilding. Latest aliases are not modified.
- All eight initial audit tasks passed CI. Final independent audit, real-device acceptance, residual-risk decision and stable promotion remain pending.

## 2.1.0-rc.5.1 (release candidate)

- UI-001 / UX-01 and UX-02: add localized navigation links to status, settings and applications; put discovery before configured source cards.
- Improve APK picker touch targets, wrapping, size display and narrow-screen admin/public layout without altering source data or update behavior.
- Translate common GitHub, APK, GPG and repository diagnostics, including known dynamic templates; preserve original identifiers and unknown diagnostic text.
- Add bilingual navigation, picker and diagnostic regression tests. Final real-browser acceptance and stable release review remain pending.

## 2.1.0-rc.5 (release candidate)

- UPDATE-008 / AUD-04: support namespaced Git release tags in history, exact release selection, all automatic channels and persisted source configuration.
- Centralize bounded ASCII tag validation; reject empty components, dot-prefixed components, invalid Git ref syntax and URL escape characters. Store the original tag and encode it once when constructing GitHub API and download URLs.
- Extend regression tests for fixed and automatic channels, APK and detached signature URLs, staging receipts, history and confirmation forms, and invalid or mismatched tags.
- UI-001 and final acceptance remain pending; stable is not promoted.

## 2.1.0-rc.4.1 (release candidate)

- SEC-004 / audit SEC-02: stop APK verification tools from inheriting service credentials, arbitrary PATH, Java/Python options and unrelated environment variables.
- Use private temporary working directories for APK inspection, disconnected stdin and closed unrelated file descriptors. Share a strict tool environment builder with repository commands and GPG, preserving synthetic NSS identity and explicit-only signing password injection.
- Add real child-process environment regression tests and timeout cleanup coverage. Document residual same-UID filesystem/network and signing-process risks; this is not a full parser sandbox.
- Stable remains blocked pending final acceptance and remaining audit work.

## 2.1.0-rc.4 (release candidate)

- SEC-003 / audit SEC-01: enforce bounded per-transport-peer and global failure limits before credential verification, including concurrent requests.
- Return HTTP 429 with bounded Retry-After without extending the failure window. Missing authentication challenges do not consume the guess budget; successful requests do not reset it. Do not trust forwarded client addresses.
- Document temporary shared-proxy lockout risk and private admin access recommendation. Add regression tests that count verifier calls, exercise concurrency, forged forwarding headers and expiration.
- SEC-004 remains pending; stable is not promoted.

## 2.1.0-rc.3.2 (release candidate)

- UPDATE-007 / AUD-02: isolate each managed package's candidate variants. Preserve the full authenticated previous package inventory on selection, transfer or APK verification failure while allowing other verified sources to publish.
- Preserve atomic signed snapshot publication and original per-slot publication floors. An all-failed or globally invalid cycle cannot publish; unchanged partial cycles do not churn snapshots.
- Report partial cycles and retained APK counts, preserve last fully successful timestamp, and retry failed sources using the existing short retry interval.
- Distinguish local staging write errors from network retry errors so storage failures still abort publication. Add real signed mixed-source, variant rollback, recovery and global failure regression tests. Legacy preview workflows remain unchanged.

## 2.1.0-rc.3.1 (release candidate)

- UPDATE-006 / AUD-03: edit, pause, resume, explicitly remove and restore individual managed APK variants. Adding still uses the verified discovery wizard.
- Preserve permanent slot numbers, published filenames, signer pins and retired versionCode/SHA-256 floors. Existing configurations default to enabled variants. Removal does not free or renumber a slot.
- Download only enabled variants; keep paused variants' published bytes, exclude removed variants from the next successful signed snapshot, and enforce original publication floors on restoration.
- Add administration, configuration and real signed APK lifecycle regression coverage. UPDATE-007 remains pending: a failed source still blocks the publication cycle.

## 2.1.0-rc.3 (release candidate)

- UPDATE-005 / AUD-02: generalize recognized numeric and prerelease version tokens in APK filenames, preserving surrounding literal text and issue identifiers. Unknown or ambiguous conventions retain exact filters with a warning.
- Show editable filename filters in the certificate review and require each filter to match only its corresponding inspected APK among the original release's APKs. Do not modify existing slot order or append overlapping variants. Certificate pins and other reviewed settings remain protected.
- Add regression tests for the audited beta transition, standard prerelease transitions, architecture separation, invalid or ambiguous filter edits and existing slot overlaps. Existing source configuration is not migrated automatically.
- UPDATE-006 and UPDATE-007 remain pending; a failed source still blocks the publication cycle. Stable remains blocked.

## 2.1.0-rc.2 (release candidate)

- SEC-002 / AUD-01: separate APK inspection from source persistence. Show exact inspected APK metadata and SHA-256 certificate/file digests. Require independently obtained expected certificate fingerprints and explicit confirmation.
- Use bounded, expiring, single-use server-side review tickets; confirmation cannot alter selected APKs, retention, channel or signer pins. Preserve existing source trust and variant order.
- Extend authenticated/CSRF-protected discovery flow, Russian translations and regression tests. Stable remains blocked by remaining audit findings.

## 2.1.0-rc.1.2 (release candidate)

- Make administration port startup tests deterministic and diagnostic: one isolated read-only runtime container, bounded child processes using the real entrypoint, per-port results and exact expected errors, including a real occupied socket.
- Check that invalid configuration does not initialize storage and rejected listeners do not create a signing identity. Do not suppress failures or relax application port validation.
- RC.1.1 passed the corrected arbitrary UID/GID test but did not publish. No runtime behavior or data layout changes.

## 2.1.0-rc.1.1 (release candidate)

- Avoid false SIGPIPE failures in CI by saving Docker logs and HTTP response bodies/headers before matching with grep -q.
- Keep pipefail enabled, preserve the original assertions, and require successful producer exit statuses. No application or data layout changes.
- RC.1 stopped before publication. RC.1.1 must pass the complete CI workflow and final TrueNAS integrity acceptance before stable promotion.

## 2.1.0-rc.1 (release candidate)

- Record successful alpha.16.1 user acceptance of static XML icons, existing raster icons, source/settings persistence and repeated updates on TrueNAS; real F-Droid install/update and discovery acceptance remain passed.
- Refresh Russian and English README, single-container Docker/TrueNAS installation, upgrade and backup guidance, current licensing notices and release security review.
- Preserve the tested alpha.16.1 application behavior; no new runtime features. Final RC CI, live signing-key/APK integrity checks and review of residual dependency findings remain required before stable release. Do not change the stable latest tag.

## 2.1.0-alpha.16.1 (development)

- Preload Android/ZIP codecs, lxml helpers and the required Pillow image decoders before activating the worker's filesystem restrictions. Avoid loading all optional Pillow plugins.
- Report fixed worker failure phases and timeout/I/O outcomes without exposing parser-controlled text. Preserve seccomp, memory/CPU/file limits and the signed adaptive-icon integration gate.
- Address the alpha.16 confined-render integration failure; the specific cause remains subject to the new CI diagnostics.

## 2.1.0-alpha.16 (development)

- Add a static Android XML icon fallback based on the verified WEB-001B prototype: adaptive icons, square VectorDrawable, solid rectangular shapes and bounded resource resolution. Preserve the existing raster priority.
- Run the new XML parser/renderer in a separate, resource-bounded subprocess with a fail-closed Linux seccomp allowlist, no inherited secrets, only a read-only APK and a bounded raw pixel result. Unsupported resources or unavailable isolation leave the icon absent.
- Advance the icon schema so existing snapshots are rebuilt and signed using the existing identity, even with no new APKs.
- Add a real signed adaptive-icon fixture, sandbox denial checks, image color checks and HTTP/hash verification. No change to APK signatures or admin settings.

## 2.1.0-alpha.15 (development)

- Resolve shortened launcher resource paths from the verified APK resource table when the fdroidserver 2.4.2 extractor cannot find an icon. Normalize bounded PNG/WebP rasters, use the existing F-Droid signing pipeline, and verify signed icon size and hash before switching snapshots. XML-only icons remain optional; the catalogue shows a local placeholder.
- Rebuild an existing managed snapshot once for the icon schema even when the APK inventory is unchanged, without replacing the signing key or re-downloading paused APKs.
- Search GitHub, browse release history and add selected APKs without navigating away from the administration page; replace only the source workflow and focus the result. Preserve authentication, CSRF, release tickets, progress and ordinary form submission fallback.
- Add resource-resolution, signed icon HTTP, one-time rebuild and discovery regression tests.

## 2.1.0-alpha.14.1 (development)

- Derive the CI-built OCI image version label directly from VERSION; remove the stale hard-coded Dockerfile label that blocked alpha.14 publication.
- Validate runtime image version and revision immediately after building, and report exact metadata mismatches during publication. Preserve all tested-image identity and publication checks.
- No application or data layout changes from alpha.14.

## 2.1.0-alpha.14 (development)

- Compact public catalogue cards with local application icons when available and distinct counts for version names and APK variants in the latest displayed version.
- Expand APK choices to select retained versions and explicitly select among variants using indexed ABI metadata, versionCode and file size; never infer missing architecture from a filename. Single-file apps retain a direct download.
- Enlarge the existing repository QR code in a responsive keyboard-accessible native dialog. English and Russian; no external image sources or changes to signing, storage or update behavior.

## 2.1.0-alpha.13.3 (development)

- Replace the technical source summary line with responsive cards showing repository name and link, Android package ID, configured update state, channel, APK variant count and retention per variant.
- Keep source settings and technical filters expandable, with distinct secondary and destructive actions. Preserve existing source configuration, permission checks and update behavior.

## 2.1.0-alpha.13.2 (development)

- Clarify the release channel labels in English and Russian to explain that all releases include Alpha, Beta and RC. No change to release-selection logic or stored configuration.

## 2.1.0-alpha.13.1 (development)

- Choose the update channel alongside the repository URL, before listing APKs. Stable and pre-release channels go directly to the applicable release; only fixed-version mode opens release history.
- Use identical release-selection logic for discovery and scheduled updates; bind the selected channel to the server-side APK selection ticket.
- Preserve the repository URL and channel when discovery fails. Existing configurations and storage are unchanged.

## 2.1.0-alpha.13 (development)

- Browse published GitHub release history with pagination, tag, date and stable/pre-release labels before choosing APK variants.
- Configure stable, pre-release-only, all published releases or an exact release tag per source; existing sources keep stable by default. Drafts remain excluded; all APK signature, versionCode and anti-rollback checks remain active.
- Support editing the update channel of existing sources, preserving signer pins and variant slots. Fixed tags select one release, not historical backfill into an already newer repository.

## 2.1.0-alpha.12.7 (development)

- Support arbitrary nonzero numeric UID/GID using a private NSS identity for unknown users/groups; preserve sanitized tool environments for Java and GPG without changing kernel credentials or system account files.
- Allow volume-less web startup with a private temporary data directory when the pristine image's default /data is unwritable. Never fall back for mounted, explicitly configured or populated storage; warn about nonpersistent data.
- Keep default 10001:10001 and existing 568:568 support. Add integration and HTTP tests for mixed and previously unknown numeric identities, read-only root with tmpfs, and restart/recreation.

## 2.1.0-alpha.12.6 (development)

- Support TrueNAS apps UID/GID 568:568 with a named non-root account and operator-provisioned writable persistent storage. Keep default image UID/GID 10001:10001 for compatibility.
- Check storage access at startup and report failing directory and effective UID/GID. Warn when a persistent mount is not detected, without changing ownership or permissions.
- Test real APK signing/publication under both users and container recreation with separate 568-owned mounts. Serialize main CI to avoid interrupting in-progress releases.

## 2.1.0-alpha.12.5 (development)

- Report live authenticated update stages and individual APK download progress; refresh only the status panel without losing unsaved form edits.
- Reuse already authenticated APK bytes when the GitHub SHA-256 and size match the same variant's published inventory; retain signature, GPG and downgrade checks.
- Log cycle stages and safe failure details for TrueNAS diagnostics.

## 2.1.0-alpha.12.4 (development)

- Accept the public HTTPS site address in the administration settings and append /fdroid/repo automatically. Show a live preview of the resulting repository URL.
- Preserve explicitly supplied /repo and /fdroid/repo addresses and existing signed repository identities. No change to public routes, keys or stored settings format.
- Cover short URLs, existing full URLs, invalid URLs, and activated repository settings in regression tests.

## 2.1.0-alpha.12.3 (development)

- Give admin buttons, checkboxes and details proper pointer/hover/focus feedback; show localized busy state on form submission and prevent repeat submissions using a CSP-hashed script.
- Preserve the release picker, checked APKs and retention when inspection fails. Explain same-versionCode conflicts with actual package, versionCode and filenames; advise selecting a single compatible or universal APK. Distinct-versionCode variants remain supported without changing original APK signatures.
- Reject empty selections with a visible localized error.

## 2.1.0-alpha.12.2 (development)

- Russian and English administration interface, browser language detection, persistent language cookie, localized common errors and update statuses; retain technical details for unrecognized errors.
- Administrator password policy: 6–128 printable characters, uppercase/lowercase ASCII letters, digit and one of !@#$%^&*-_. Existing environment passwords must meet the new policy. Use a longer unique password for exposed deployments.

## 2.1.0-alpha.12.1 (development)

- Fix source collection for historical Debian control metadata. Verify files including the DSC against the authenticated exact-version APT Sources record, with strict Snapshot fallback and SHA-256 verification. Add regression tests for whitespace, version mismatches and modified files.

## 2.1.0-alpha.12 (development)

- Automatically publish a new prerelease version from main after successful CI, without rebuilding the tested image. Verify archive checksum, image ID, revision and version labels.
- Publish the exact Debian source packages and project source/build materials with the GitHub prerelease before pushing its versioned GHCR image. Fall back to Debian Snapshot for archived source versions.
- Never overwrite a different existing image under the same tag. Keep latest and stable releases unchanged.

## 2.1.0-alpha.11 (development)

- Remove a published application and its variants from the signed index with explicit confirmation; restore the source without resetting its original signer or version floor.
- Allow signed empty managed repositories while keeping the legacy migration checks strict.
- Automatically prune superseded snapshots after successful cycles, retaining current, newest preceding and all snapshots younger than 24 hours. Display cleanup count and warnings.

## 2.1.0-alpha.10 (development)

- Optional isolated administration listener via FDROID_ADMIN_PORT. Default shared mode remains unchanged; isolated mode returns 404 for every /admin route on the public port.
- Both listeners share one management instance, configuration and update worker. The private listener does not serve APKs. Invalid or conflicting ports fail startup.
- Provide optional compose.admin.yml with loopback-only admin publication by default; test actual HTTP access, CSRF and switching modes with retained settings and APK files.

## 2.1.0-alpha.9 (development)

- Support selecting multiple APK variants for one Android package, with independent version retention and rollback floors. Require one common signer and distinct versionCodes across published variants, as required by the compatible F-Droid index.
- Append additional discovered variants to an existing source without changing its signing pin, repository key or existing variant history. Existing alpha.7/8 APK filenames and floor remain compatible.
- Report individual variant update results. Reject ambiguous matching or versionCode conflicts without replacing the public snapshot.

## 2.1.0-alpha.8 (development)

- Allow adding and editing sources after scheduler activation, with immutable Android package ID and signer pin for existing sources.
- Pause or resume automatic downloads per source while retaining published APKs. Apply retention changes even when the latest release is unchanged.
- Allow changing repository name, description and interval without changing the URL or signing key. Request a cycle when managed settings change.
- Permanent deletion of published packages and multiple variants of one package are pending.

## 2.1.0-alpha.7 (development)

- Connect the browser-configured sources to a serial automatic update worker, with explicit first activation, persistent scheduling, manual update requests and a status panel.
- Create a persistent private signing identity and publish verified signed snapshots atomically. Keep all APKs and temporary copies on the repository volume.
- Preserve the last publication on errors and reject unknown downgrades and changed signing certificates. Existing source edits and multiple variants of one package are pending, as is snapshot garbage collection.

## 2.1.0-alpha.6 (development)

- Discover GitHub stable release APKs in the admin UI and select them without entering package IDs or signer fingerprints. Inspect selected APKs and pin the verified first-use Android certificate; derive conservative filename filters.
- Optional GPG verification for all sources; configured pins remain enforced. Multiple distinct Android packages can be added together; multiple variants of one package are pending update-engine support.
- Fix HTTP CI extraction of a single CSRF token from the multi-form page. Scheduled publication is still pending.

## 2.1.0-alpha.5 (development)

- Manage initial GitHub sources from the authenticated administration page: add, edit and remove repository URLs, Android IDs, APK filters, signer pins and retention counts.
- Store validated configuration atomically in the application data directory in the existing updater-compatible format. Prevent duplicate package IDs and unsafe or unauthorized changes.
- Editing is currently limited to before initialization; automated downloading from the managed UI and GPG public-key import remain pending.

## 2.1.0-alpha.4 (development)

- Replace direct fdroidserver Python imports with an independent OpenJDK JAR verifier. Keep fdroidserver as an external CLI for index generation.
- Require one authenticated JSON payload and the pinned repository certificate; allow legacy SHA-1 only for v1 indexes in the isolated verification process. Reject MD5, weak RSA keys and unsigned or extra payloads.
- Retain the current GPL license until the replacement passes CI and the proposed noncommercial licensing and catalog implications are resolved.

## 2.1.0-alpha.3 (development)

- Replace the active two-container preview with a single WSGI service for the public catalog and administration.
- Serve published APKs in bounded chunks with HEAD and single-byte-range support; reject unsafe paths and symlinks.
- Prepare `/data/repository` as an optional independent bulk-storage mount for public snapshots, staging, workspace and baseline. The managed scheduler and split fresh baseline are still pending.
- Keep historical 2.0.0 Compose examples for existing installations; their released images are unchanged.

## 2.1.0-alpha.2 (development)

- Start an authenticated management UI on empty persistent storage without a signing key or applications.
- Save repository URL, name, description and interval atomically; prevent unauthenticated and cross-site form writes.
- Use named volumes in the TrueNAS Custom App example and separate service health from repository publication readiness.
- Source management and the managed update scheduler are not connected in this preview; the standalone serve command remains available.

## 2.1.0-alpha.1 (development)

- Add a normal service entrypoint for fresh deployments: initialize once, verify existing data on restart and schedule release checks automatically.
- Refuse to initialize over partial repository data or change an existing repository URL.
- Add a two-container TrueNAS Custom App YAML example with independent persistent storage. Admin UI and candidate publication remain pending.

## 2.0.0 (2026-12-03)

- Prepare the first stable version after RC.3.4; no changes to signing identity, repository format or update logic.
- Include GPL-3.0-only project licensing, third-party notices and exact project revision link.
- Use packaged web assets and Nginx configuration in migration Compose rather than host bind mounts.
- Publish the tested updater and web images without rebuilding. Version-specific source and notice materials are available in the GitHub release.

## 2.0.0-rc.3.4

- Remove the white image background from repository branding. Keep the white background and padding only on the connection QR code, preserving its quiet zone.
- Add a regression test for separate logo and QR styles. No changes to APKs, signing keys or repository data.

## 2.0.0-rc.3.3

- Use the repository's validated local PNG icon as the browser favicon once the image has loaded. Include the signed icon hash in the URL to refresh cached icons after branding changes.
- Include a generic SVG fallback and support conventional favicon.ico requests with a redirect to the standard repository icon or generic fallback.
- Preserve PNG alpha transparency. No new runtime dependencies, APK changes or signing format changes.
- Test favicon path validation, cache invalidation and Nginx fallback routing.

## 2.0.0-rc.3.2

- Replace the historical development-oriented README with user-facing installation, configuration and operation guidance, in English and Russian.
- Record the RC.3.1 server security regression tests, dependency scan results and full reachable Git history scan.
- Add a digest-pinned Gitleaks history scan to the CI verification gate, with redacted output and a nonzero failure exit. No runtime dependency or repository format changes.

## 2.0.0-rc.3.1

- Initialize the publication floor during first preparation and fail closed if an initialized repository loses it. Refuse preparation over any existing current pointer, including a dangling symlink.
- Verify repository icon size and SHA-256 against authenticated v2 index metadata before reuse, publication or offline integrity checks.
- Add regression tests for missing publication floor, tampered icons and prevention of accidental reinitialization.

## 2.0.0-rc.3

- Add a standalone installation Compose file and example environment configuration, with an explicit one-time setup service and ordinary updater/web services.
- Add fresh-install to initialize a new key and baseline, prepare a signed public snapshot, complete the first verified update and validate the publication floor. Refuse nonempty repository volumes; never overwrite existing signing identities.
- Bundle landing-page assets and Nginx configuration into the web image. Preserve old bind-mounted deployment compatibility.
- Add web readiness checks and bounded log rotation. Keep automatic cleanup opt-in.
- Test the one-command installation and refusal to reinitialize in the genuine APK integration test; test packaged web routing in CI.

## 2.0.0-rc.2.3

- Apply optional owner-controlled branding to an existing repository during the normal verified publication cycle, preserving signing identity, URL, APK retention and connection files.
- Trigger publication for changed branding even when no APK has changed. Reject invalid configuration and unsafe icon paths before publishing, and verify generated branding before switching the public snapshot.
- Test signed metadata, icon replacement, unchanged subsequent cycles and invalid configuration preserving the previous snapshot.

## 2.0.0-rc.2.2

- Configure name, description and sanitized PNG icon during fresh initialization.
- Display repository metadata and a constrained local icon path in the landing page. Add Russian and English UI with browser-language detection and explicit selection.
- Test branding in genuine signed indexes and validate language selection and safe icon paths.
- Existing repositories can upgrade the web UI without reinitializing. Changing an already initialized repository's signed branding is not yet supported.

## 2.0.0-rc.2.1

- Generate onboarding link and QR image from verified repository identity after indexing, without exposing credentials or indexing helpers as apps.
- Publish a new signed snapshot for existing RC.2 repositories missing both helpers; reject unexpected changed generated helpers and preserve authenticated legacy helpers.
- Report onboarding state in migration-check; exercise new and upgraded repositories and tamper rejection in integration tests.
- Validate bootstrap and fresh Compose combinations in CI.

## 2.0.0-rc.2

- Add explicit fresh-init for a new repository with independently pinned APK signers and required upstream GPG checks. Create a new signing identity and signed baseline atomically, refusing to overwrite initialized data.
- Add isolated bootstrap and fresh Compose files; reuse the verified migrated publishing and cleanup engine without touching existing installations.
- Exercise fresh bootstrap, rejection of a wrong pin, reinitialization refusal and signed publication in the real APK integration test.
- The initial connection link is printed by fresh-init; automatic landing-page QR/link generation for fresh repositories is not included yet.

## 2.0.0-rc.1.4

- Add offline migration-check for initialized migrated repositories and isolated restored copies. Require the original signing identity, verified current indexes/APKs, preserved onboarding files and a compatible publication floor.
- Test restoring independent fixture directories, missing floor, an older signed snapshot and modified APK bytes. No change to the live publishing or retention policy.
- Document recovery validation and remaining limitations.

## 2.0.0-rc.1.3

- Return relative Nginx redirects behind the TLS reverse proxy, preserving the public HTTPS origin instead of exposing internal port 8080.
- Check the redirect Location header and follow the redirect in CI.

## 2.0.0-rc.1.2

- Build a dedicated Nginx image with Alpine security upgrades to address fixable OpenSSL and libxml2 findings identified during production rehearsal.
- Run web routing tests against the patched image and gate publication of both updater and web images on Trivy.
- Use matching web-<version> tags in the existing GHCR package and the migration/production Compose stack. Preserve the existing repository data, bindings and signing keys.

## 2.0.0-rc.1.1

- Rank cleanup snapshots by authenticated v2 repository timestamps instead of mutable directory modification times.
- Preserve ties at the backup cutoff; reject invalid or future signed timestamps and unknown current files before any deletion.
- Extend regression coverage for changed directory mtime and invalid timestamps, plus offline real signed snapshot dry run.

## 2.0.0-rc.1

- Add dry-run migrated snapshot and proven expired staging cleanup, with explicit apply and scheduler opt-in. Preserve current, two backups and snapshots younger than 48 hours.
- Refuse cleanup on unverified managed snapshots or publication floor mismatch.
- Add explicit private-LAN production Compose override using the existing validated volumes and documented cutover/recovery procedure.
- No automatic traffic switch; server rehearsal and cleanup verification remain required.

## 2.0.0-beta.4.1

- Fix landing root routing: use an internal rewrite to a file served with root, avoiding Nginx appending index.html to a file alias.
- Strengthen HTTP smoke checks for the landing page, both assets, CSP, redirect and internal-only index route. Avoid curl/grep early pipe closure under pipefail.
- Keep all integration tests and Trivy publication gates enabled.

## 2.0.0-beta.4

- Restore the repository landing route with responsive local assets, connection link, QR code and index-derived app catalog.
- Add strict single-app inspection via --app, preserving explicit signer trust requirements for official Lagrange Reader.
- Extend real APK integration to cover adding a second app, unpinned app skipping and original bytes preservation.
- Test landing routing, safe catalog paths, and connection URL validation in CI. No production cutover or automatic trust of new signers.

## 2.0.0-beta.3.1

- Refresh all installed Debian packages during image construction, including inherited libraries such as libzstd1 (CVE-2026-124851).
- Pull fresh base images and rebuild the publish image without cached layers before the unchanged Trivy vulnerability gate.
- Delay registry login until the exact image passes the scan. No CVE exceptions or disabled security checks.

## 2.0.0-beta.3

- Require independently pinned detached OpenPGP signatures for v2rayNG downloads in the migrated preview and CLI verification paths; support optional per-app GPG pins.
- Bound detached signature downloads and verify with a fresh isolated GPG home, exact primary fingerprint and strong hash policy.
- Add real offline GPG integration tests for valid, tampered, wrong and missing keys.
- Scan the exact publish image with pinned Trivy; report HIGH/CRITICAL and block fixable HIGH/CRITICAL or scanner failure.
- Existing signed legacy inventory is unchanged; production cutover and old keyring verification remain pending.

## 2.0.0-beta.2

- Add migrated preview scheduler backed by signed published history and a persistent publication floor.
- Preserve legacy filenames and retained history, skip known older releases, reject unknown downgrades and disable unpinned new apps.
- Rebuild with the original signing key and atomic public snapshot switch; block resetting an initialized preview with migration-prepare.
- Extend genuine APK integration test and add two policy tests. No production cutover, upstream GPG parity or automatic cleanup yet.

## 2.0.0-beta.1

- Add an offline real signed APK integration gate to CI, covering staging, verification, downgrade rejection, retention, signed index reuse, legacy onboarding-file migration and failed migration rollback.
- Keep Android framework fixture tooling out of the runtime image.
- No production cutover or production scheduler enabled. Further migration integration and upstream verification policy work remain pending.

## 2.0.0-alpha.7.1

- Handle signed legacy onboarding assets repo-link.txt and add-repo.png without treating them as Android APKs.
- Verify exact auxiliary records and file hashes, then export after indexing; reject unknown non-APK records.
- Add five migration regression tests and preview alias for /fdroid/repo/.
- Permit dotted alpha patch versions in CI image tagging.

## 2.0.0-alpha.7

- Add offline migration audit and candidate generation using the existing repository signing key and signed APK inventory.
- Preserve legacy APK names and versions, copy metadata, verify signed v1/v2 indexes and export only public artifacts to an isolated localhost Nginx preview.
- Add migration documentation and ten regression tests; no production cutover or scheduler integration yet.

## 2.0.0-alpha.6

- Add serial test-only update cycles, configurable interval, error retry and graceful shutdown.
- Reuse verified recent unchanged snapshots and refresh after 24 hours.
- Add persistent cycle status, structured logs, Docker healthcheck and optional guarded cleanup.
- Add thirteen scheduler regression tests. Production migration and end-to-end testing remain pending.

## 2.0.0-alpha.5

- Retain up to keep_versions accepted APKs per application, ordered by Android versionCode.
- Revalidate historical APKs and reject conflicting same-version bytes.
- Add managed snapshot manifests and explicit dry-run/apply cleanup while preserving current and previous snapshots, signing keys and version ledgers.
- Add ten retention regression tests. Production migration and automatic scheduling remain unsupported.

## 2.0.0-alpha.4

- Add isolated test repository initialization with a new persistent signing key.
- Revalidate accepted APKs, generate and verify signed F-Droid indexes with fdroidserver, then switch snapshots atomically.
- Add nine repository regression tests; preserve previous snapshots on failure.
- No production migration, nginx deployment or retention yet.

## 2.0.0-alpha.3

- Inspect signatures and Android metadata with apksigner and aapt.
- Require explicit trusted certificate pins; reject package mismatch, downgrade and same-version replacements.
- Persist verification decisions and logically quarantine rejected APKs in private staging.
- Add nine regression tests; no production publication or migration yet.

## 2.0.0-alpha.2

- Discover stable releases using GitHub API with optional token.
- Stage APKs using bounded HTTPS transfers, safe redirects, transient retries and size/digest checks.
- Record SHA-256 receipts and rehash existing files before reuse.
- Add isolated staging volume and offline mocked regression tests.
- No package/signature verification, publication or migration yet.

## 2.0.0-alpha.1

- Initialize project, strict configuration and stable APK asset selection.
- Add example configuration for v2rayNG and Lagrange Reader.
- Add seven unit tests, non-root Docker runtime, isolated Compose smoke test and GitHub Actions image publishing.
- No live downloads, signature verification, F-Droid indexing or migration yet.
