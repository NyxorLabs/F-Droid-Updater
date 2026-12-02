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

Regression tests exercise both findings with real signed APKs and indexes. CI and server results must be confirmed before treating the findings as closed.

## Remaining limits

- A complete rollback of all private/public volumes to an internally consistent old backup cannot be detected without independent evidence of the latest published state. Keep reliable backups and independently record the latest published versions.
- The trust model assumes the host administrator, Docker daemon, private configuration, baseline and signing-key storage are trusted. A compromised host or signing key is outside this review's protection.
- The browser landing page does not itself verify F-Droid index signatures. The F-Droid client verifies the repository signing identity and indexes.
- The explicit icon check is not a complete cryptographic audit of every optional app artwork or compatibility file.
- Upstream GPG verification is required only by configured policy. Android signer pins must be verified independently.
- Image scans may report unfixed vulnerabilities. A passing scan does not mean zero vulnerabilities.
- Repository history secret scanning, dependency vulnerability review, actual HTTPS client tests, and an external security assessment are separate from this source review.
