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
