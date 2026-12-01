# Changelog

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
