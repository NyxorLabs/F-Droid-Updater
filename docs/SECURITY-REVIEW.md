# Security review — RC.3.1

Manual source review of RC.3, followed by targeted hardening. This is not an independent penetration test or a certification.

## Reviewed controls

- GitHub HTTPS host allowlists, credential stripping on redirects, bounded payload sizes, release asset selection, retry policy and private staging.
- Explicit Android certificate pins, application ID and version checks, detached GPG verification where configured, and no APK re-signing.
- Signed v1 and v2 index verification, original key identity, APK hashes, read-only baseline, publication pointer and guarded retention.
- Bootstrap isolation, one-time setup, non-root updater, read-only root filesystem, dropped capabilities, public-only read-only web mount, and private reverse-proxy bind by default.
- Scanner archive SHA-256 pin, package upgrades and CI scan gate for fixable HIGH/CRITICAL vulnerabilities.

## Findings addressed in RC.3.1

1. A missing publication floor previously allowed a normal cycle to recreate it from the current signed snapshot. That snapshot might be older than the last publication. Initial preparation now writes the floor, subsequent cycles require it, and preparation refuses an existing public pointer. The floor is checked against the baseline. A crash during first preparation may require manual recovery; fail closed rather than recreate state.
2. The signed index authenticated the icon metadata but routine verification did not compare the served icon bytes against its hash. Now the signed repository icon path, size and digest are verified before snapshot reuse, generation and recovery checks.

Regression tests exercise both findings with real signed APKs and indexes. CI run [46850627569](https://github.com/NyxorLabs/F-Droid-Updater/actions/runs/46850627569) passed. On 2026-12-02 both failures were reproduced against a dedicated RC.3.1 test repository: missing floor rejected without regeneration, altered icon rejected by the offline check and scheduler, and public pointer preserved. The restored files and signing key matched their original SHA-256 values; a normal cycle completed successfully and both services became healthy.

## Remaining limits

- A complete rollback of all private/public volumes to an internally consistent old backup cannot be detected without independent evidence of the latest published state. Keep reliable backups and independently record the latest published versions.
- The trust model assumes the host administrator, Docker daemon, private configuration, baseline and signing-key storage are trusted. A compromised host or signing key is outside this review's protection.
- The browser landing page does not itself verify F-Droid index signatures. The F-Droid client verifies the repository signing identity and indexes.
- The explicit icon check is not a complete cryptographic audit of every optional app artwork or compatibility file.
- Upstream GPG verification is required only by configured policy. Android signer pins must be verified independently.
- Image scans may report unfixed vulnerabilities. A passing scan does not mean zero vulnerabilities.
- Actual HTTPS client tests of the new release and an external security assessment are separate from this source review.


## Dependency and repository-history checks (2026-12-02)

The published RC.3.1 build's Trivy log reported:

| Image | HIGH | CRITICAL | HIGH/CRITICAL with available fixes |
| --- | ---: | ---: | ---: |
| Updater, Debian 13.8 | 195 | 15 | 0 |
| Web, Alpine 3.24.4 | 0 | 0 | 0 |

These are package-level findings, not a count of distinct exploitable flaws in this application. The critical findings were attributed to python3-pil (7), python3-pil.imagetk (7) and libxml2 (1). Simulated removal of python3-pil.imagetk would remove fdroidserver, androguard and matplotlib. Keep the supported distribution dependency chain rather than forcibly breaking package dependencies. Unfixed vulnerabilities remain a release risk, particularly for parsers handling untrusted inputs; continue rebuilding against patched base images and reviewing advisories. This review does not prove that the findings are unreachable.

A separate mirror clone of the public Git repository at commit 4cac08ad46efa2bd796e7b5812421659cc86af74 contained one advertised ref (refs/heads/main), 27 commits and 452 objects. git fsck --full succeeded. A filename check found no matching key or credential filenames; Gitleaks v8.30.1 scanned all 27 commits with zero findings and exit status 0. No claim is made about deleted/unadvertised refs, unreachable server-side objects, external logs, or secrets outside the scanner's rules. From RC.3.2 the CI verification workflow scans reachable history with a digest-pinned Gitleaks image and redacted output before publication.

## Stable 2.0.0 and repository maintenance

The tested Stable images were published by [run 47154009994](https://github.com/NyxorLabs/F-Droid-Updater/actions/runs/47154009994). The recorded Stable updater scan reported 197 HIGH and 15 CRITICAL findings, with no findings blocking the available-fix gate. See the [release](https://github.com/NyxorLabs/F-Droid-Updater/releases/tag/v2.0.0). The later full-history scan flagged one public SHA-256 checksum in the historical release-consolidation script, not an API credential. Its exact fingerprint is listed in .gitleaksignore; all other findings remain blocking. No history rewrite or runtime changes are needed for that finding.


## 2.1 managed architecture — release candidate review (2026-12-05)

The current single-container service differs from the earlier two-image architecture described above. Waitress serves the public snapshot and authenticated administration in the same process, alongside a single update worker. There is no separate read-only web-container mount boundary. The runtime defaults to non-root and supports arbitrary nonzero UID/GID. The Compose example drops all capabilities, uses no-new-privileges, read-only root filesystem and writable /tmp. Host-level access controls, TLS and protecting /data remain essential.

### Verified evidence

[alpha.16.1 CI run 47526957950](https://github.com/NyxorLabs/F-Droid-Updater/actions/runs/47526957950), revision 822a415e05df12786c773ef64c13268701f6bdb4, passed 141 Python unit tests, 8 web tests and 3 real signed APK integration tests under each of five UID/GID configurations. It also passed HTTP Custom App/storage tests, isolated admin listener checks, reachable Git history secret scanning, corresponding-source/notice checks and the image publication gate. User acceptance confirmed update channels, deletion, catalog/QR, in-place APK discovery, F-Droid install/update, XML icons in web/client, preserved applications/settings after update and successful subsequent update checks. Independent before/after key and unchanged-APK hash evidence on the live test installation is still required.

### Icon renderer and limits

The raster fallback resolves the manifest icon ID via the APK resource table. The XML fallback accepts a bounded subset of static Android drawables. It uses a fresh child process with sanitized environment, closed unrelated descriptors, read-only APK stdin, fixed-length raw RGBA result, memory/CPU/file limits and a wall-clock timeout. Before parsing, it loads a fail-closed seccomp allowlist; the CI probe confirms that opening the fixture private key, creating a socket and signaling the parent are denied. Unsupported inputs and confinement failures are refused. PNG encoding in the parent receives raw fixed-size pixels rather than compressed child-controlled images. Signed icon paths, size and digest are checked before publication.

These are targeted regression checks, not a penetration test or a proof of complete isolation. Other APK parsing paths (fdroidserver, Androguard, raster extraction, Java and Android tools) are not confined by this worker. The one-container trust model has a larger common privilege boundary than the historical split service. APK signatures establish identity/integrity against trusted pins, not benign content. Resource limits do not establish correctness for all hostile inputs. No arbitrary Android themes, gradients, animations or device-specific masks are promised.

### Dependency scan and release gate

The alpha.16.1 tested image reported 196 HIGH and 15 CRITICAL package-level findings (211 total). The CI gate for HIGH/CRITICAL findings with available fixes passed. These counts are not distinct confirmed application exploits, and the absence of a blocking finding does not prove safety. Previous review identified Pillow and libxml2 among affected packages; native parsers remain relevant risk surfaces. Rebuild against patched distribution packages when available and review RC scan results before stable publication. The remaining findings are not waived by this document. No independent audit or security certification is claimed.

RC.1 changes version metadata and documentation, not application logic. CI and the live storage/key checks must pass before stable promotion. Keep the existing stable tag and production installation unchanged until explicitly approved.

RC.1 CI stopped with exit 141 during the arbitrary UID/GID HTTP/storage smoke test after successful integration tests. The test piped Docker logs to grep -q under pipefail. RC.1.1 captures complete producer output before matching, including two similar HTTP checks. No application logic, security checks, or scan policy changed. RC.1.1 CI and live integrity acceptance remain required.

RC.1.1 passed UID/GID and storage acceptance in CI, but stopped in the invalid/conflicting administration port step without identifying which command failed. RC.1.2 runs the actual runtime entrypoint as bounded separate child processes inside one isolated test container, checks exit status and exact startup diagnostic for each invalid port and EADDRINUSE for a held port, and verifies that rejected startups do not create a signing identity. No runtime or scan-policy changes. The precise cause of the earlier failure is not established.

### SEC-003 — authentication gate (rc.4)

The former failed-auth response limiter verified credentials before rejecting excessive submissions. The new managed administration checks a bounded, process-local peer and global failure budget before invoking the verifier, under the same lock as verification and counter updates. The fixed 60-second windows cannot be extended by rejected requests and successful requests do not replenish a shared peer's budget. Regression tests count verifier invocations, exercise concurrent requests, distributed failures, forged forwarding headers, challenge requests and recovery after expiration. No credentials or peer data are persisted. This also temporarily limits correct credentials on an exhausted peer/global budget; sustained attackers can repeat exhaustion, particularly through a shared reverse proxy. Private administrative access and independent proxy-side throttling remain necessary. The current change does not add a session system or trust forwarded addresses. CI and final independent acceptance are pending.

### SEC-004 — child process environment (rc.4.1)

The audited `apk.run_tool` inherited the server environment, including administrator credentials and GitHub tokens. It now constructs an allowlisted environment, runs in a private temporary directory with private HOME/TMPDIR, closes unrelated descriptors and disconnects stdin. Repository commands and GPG share the allowlist builder, with explicit signing-password injection only when requested. The confined XML worker retains its independent stricter environment and seccomp policy. Synthetic NSS variables are preserved for supported arbitrary UID/GID operation. Real child-process tests verify absence of service secrets and explicit-only signing password propagation, and timeout tests verify temporary directory cleanup. Real signed integration tests exercise the existing Android, signing, index and GPG tools under the UID/GID matrix.

This change does not establish a filesystem/network sandbox for aapt, apksigner, fdroidserver or Java. A compromised same-UID parser could still access repository storage, process data or the network; fdroidserver also necessarily receives signing configuration in its current architecture. Full privilege separation would require a distinct design, filesystem access controls and compatibility tests rather than applying the existing XML worker's syscall profile to Java. The current issue's inherited-environment exposure is addressed, not all parser compromise risks. Final audit and dependency risk review remain pending.

### RC.5.1 dependency and release review (2026-12-06)

CI run [47627917058](https://github.com/NyxorLabs/F-Droid-Updater/actions/runs/47627917058) tested source revision 331ba10e8d5c5e12fcfdc0f3bac8b8a016c7bf9e and runtime image ID sha256:a43d1e6165c4bb27e109271d6c5080feb71f8def5e194d27b5944c29c4b606b0. It passed 167 unit tests, 8 web tests and 15 signed integration test executions across five runtime identities, HTTP smoke tests, secret-history scan, installed notices checks and the fixable HIGH/CRITICAL gate. Trivy 0.77.0 reported 211 package findings (196 HIGH, 15 CRITICAL) across 436 installed packages; no fixable HIGH/CRITICAL finding blocked CI. Critical entries include Pillow (python3-pil and python3-pil.imagetk) and libxml2. These parsers remain a relevant risk when handling untrusted APK contents. Do not waive these findings or assert they are unreachable. Continue patching Debian packages as fixes become available. No unsupported dependency replacement or license change is introduced. Full filesystem/process privilege separation of the APK parser and signing key is not implemented. Stable publication requires explicit review of residual risks and final independent acceptance.

RC.6 retains the scan gate and publishes a machine-readable vulnerability report for the exact exported candidate. It prepares a manual stable promotion path: successful stable builds export artifacts without publishing; promotion requires the approved run ID, source revision and image ID and verifies the downloaded image before publication. No automatic stable or latest promotion is enabled on push. The new workflow requires CI validation and a future explicitly approved stable promotion; it has not yet been exercised for stable publication.

### Final RC.6 audit follow-up (rc.6.1)

The independent RC.6 audit gave CONDITIONAL GO: original AUD-01 and AUD-02 blocking findings closed in the tested scope. F-03 resource-limited regex matching is addressed by a short-lived subprocess, two-second wall-clock and Linux CPU/address-space limits. All source selection and discovery matching of configurable filters use the bounded worker; no APKs, keys or service environment are passed. This is not a full parser sandbox. F-06 duplicate primary filter editor is removed from existing settings forms, with current filter preserved on settings saves. F-02 registry write controls and F-05 common operator description semantics are documented. F-01 parser/key boundary, F-04 actual proxy/private admin deployment, real authenticated GUI and physical Android acceptance remain open. The maintainer has not yet accepted the residual parser risk. Final exact stable image approval is still required.

### Maintainer decision and RC.6.1.1 acceptance (2026-12-06)

[CI run 47640260678](https://github.com/NyxorLabs/F-Droid-Updater/actions/runs/47640260678), revision 2137f98074df1c9353f1912c30d3fc5ef6d88d63, passed 171 unit tests, 8 web tests, 15 signed integration executions, port checks and the existing publication gate. The runtime image ID was sha256:41c011e7700bfcf4ccf1490ff0ecdbfd2b3dca76f943df40b2ddebd19a6b8615, matching the test TrueNAS container. Its scan still reports 196 HIGH and 15 CRITICAL package findings, with no blocking fixable findings. The signing key, settings and eight APK hashes matched the earlier RC baseline; apps.yml changed and exact field-level changes were not established. The comparison was against an older baseline, not a contemporaneous pre-upgrade capture. Seven HTTP checks confirmed public catalog availability, public admin/status denial, private admin authentication and no APK index on the admin listener. The authorized private UI was observed. The maintainer confirmed password rotation and that the private administrative port is not exposed to the internet; these confirmations are not an independent external reachability test.

The maintainer explicitly accepts the enumerated residual risks for 2.1.0: the known unfixed dependency findings, incomplete parser/key privilege separation, lack of extra container hardening options in the standard TrueNAS Custom App form, and HTTP administration restricted to the trusted network. Continue to recommend HTTPS, least privilege, restricted write access, trusted APK sources and protected complete backups. This decision does not classify the findings as non-exploitable and does not waive the fixable HIGH/CRITICAL gate. Reassess the exact numeric candidate scan before publication, particularly if findings change. Stronger parser/key privilege separation is planned for 2.2.0. No permission to publish the stable release or modify latest is implied.
