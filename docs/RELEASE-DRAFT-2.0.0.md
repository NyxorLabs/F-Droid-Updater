# F-Droid Updater 2.0.0 — unpublished draft / Черновик релиза

**DO NOT PUBLISH / НЕ ПУБЛИКОВАТЬ:** source and notice review is not yet approved. This draft stores review materials, not a complete corresponding-source offer or a released binary.

Tested project revision: `71d28f7459d967338d031c47e01bea6c703181a1`.
[Successful stable CI](https://github.com/NyxorLabs/F-Droid-Updater/actions/runs/47112717242).

## What's new / Что нового

- Automated Android APK release mirroring, original developer signatures, optional required OpenPGP verification.
- Signed repository indexes, atomic publication, retention and guarded cleanup.
- Russian and English web catalog, repository branding, QR and connection link.
- Docker Compose installation and existing-repository migration without replacing the signing key.
- GPL-3.0-only project code; third-party licenses remain applicable.

## Review attachments

- `source-materials-2.0.0-draft.tar.gz`: stable source identity, dependency sources and preliminary notices, including base-layer supplement.
- `debian-verification-2.0.0.tar.gz`: final 302-source-version / 972-file verification report and retained DSC files.
- `project-source-2.0.0.tar.gz`: exact tested project source.
- `SHA256SUMS`: attachment checksums.

All attachments are preliminary review evidence. No images are uploaded to GHCR by this workflow. The original source candidate must not be rebuilt or silently replaced. See [release decision record](https://github.com/NyxorLabs/F-Droid-Updater/blob/release/stable-source-review/docs/RELEASE-REVIEW-2.0.0.md).

## Outstanding decisions

Complete notice and build-input provenance review, establish durable public corresponding-source access, confirm rights, and address earlier published RC images. The 197 HIGH and 15 CRITICAL updater findings remain; the available-fix gate passed. No final release approval is implied.
