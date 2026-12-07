# Development roadmap

This roadmap tracks the 2.1 development series. Implemented functionality must pass CI and later TrueNAS acceptance before the stable release. Existing production installations are out of scope for this series.

| Task | Scope | Status |
| --- | --- | --- |
| CORE-001 | Single container, separate optional APK storage | CI passed |
| ADMIN-001 | Authenticated administration and GitHub release picker | CI passed |
| UPDATE-001 | Automatic download, verification and signed publication | CI passed |
| ADMIN-002 | Live source management, pause/resume and editable repository settings | alpha.8 CI passed |
| UPDATE-002 | Multiple APK variants per Android package with distinct versionCodes and independent history | alpha.9 CI passed |
| ADMIN-SEC-001 | Optional isolated administration listener | rc.6.1.1 TrueNAS HTTP 7/7 and authorized UI passed; private exposure and password rotation confirmed by maintainer |
| UPDATE-004 | GitHub release history, pre-release channels and exact tags | alpha.13.3 CI and user acceptance passed |
| UPDATE-003 | Remove published applications and prune obsolete snapshots | alpha.13.3 user acceptance passed |
| RELEASE-001 | Automated versioned image publication and corresponding license/source materials | alpha.12.1 CI and publication passed |
| INSTALL-001 | TrueNAS Custom App acceptance | rc.1.2 user acceptance: before/after SHA-256 identical for keystore, settings, source configuration and all 8 APKs |
| WEB-001 | Compact public catalog, version/ABI selection, local icons and QR enlargement | alpha.16.1 CI and user acceptance passed |
| WEB-001A | Resource-table icon fallback and signed icon HTTP validation | alpha.15 CI passed; PNG/WebP icons confirmed on TrueNAS |
| ADMIN-004 | In-place APK discovery and result focus | alpha.15 CI and browser acceptance passed |
| CLIENT-001 | Real F-Droid client connection, refresh, original icons, install/update | alpha.15 client acceptance passed; alpha.16.1 original XML icon confirmed in client |
| WEB-001B | Confined static Android XML icon rendering | alpha.16.1 CI passed; user acceptance 6/6 including Lagrange in web and F-Droid |
| SEC-001 | Release security review and dependency scan | rc.6.1.1 gate passed (196 HIGH, 15 CRITICAL, no blocking fixable findings); maintainer accepted stated residual risks 2026-12-06; exact 2.1.0 scan pending |
| DOCS-001 | Current single-container installation and bilingual README | rc.1.2 documentation updated; acceptance pending |
| RELEASE-002 | 2.1.0 stable | RC.6 CONDITIONAL GO; targeted RC.6.1.1 CI and TrueNAS listener acceptance passed; numeric candidate authorized for build only; exact image and Android acceptance, registry permissions and explicit publication approval pending |
| SEC-002 | AUD-01: explicit certificate review before saving discovered sources | rc.2 CI passed; final independent acceptance deferred |
| UPDATE-005 | AUD-02: prerelease filename filters | rc.3 CI and publication passed; final acceptance deferred |
| UPDATE-006 | AUD-03: variant lifecycle | rc.3.1 CI and publication passed; final acceptance deferred |
| UPDATE-007 | AUD-02: independent source updates | rc.3.2 CI and publication passed; final acceptance deferred |
| SEC-003 | Audit: authorization throttling | rc.4 CI and publication passed; final acceptance deferred |
| SEC-004 | Audit: parser environment isolation | rc.4.1 CI and publication passed; final acceptance deferred |
| UPDATE-008 | Audit: slash in Git tags | rc.5 CI and publication passed; final acceptance deferred |
| UI-001 | Audit: localization and mobile navigation | rc.5.1 CI and publication passed; final acceptance pending |
| INSTALL-002 | Official TrueNAS Community catalog submission | Planned |

## ADMIN-SEC-001 — Administration access isolation

### Required behavior

- Default: one HTTP listener on container port 8080, serving the public repository and authenticated administration at /admin/.
- Optional: configure a separate administration port. The container remains a single application/container, using the same persistent settings, signing identity, update worker and admin authorization.
- In separate-port mode the public listener must not serve or redirect to administration endpoints: /admin, /admin/ and all admin subpaths return 404, regardless of credentials or HTTP method. The administrative listener serves only the administration routes, with an appropriate root redirect and health endpoint; it does not need to serve the public APK catalog.
- Keep existing authentication, CSRF checks and failed-login throttling in both modes. Hiding a path or changing a port is not a substitute for authorization.
- Support independent host port publishing/binding, so only the public listener is exposed by the public reverse proxy and the administration listener can be restricted to a LAN, VPN or private reverse proxy. Do not rely on untrusted forwarding headers to enforce access.
- Do not expose a second port by default. Configuration is applied at container startup, without changing the repository URL, data or signing key.

### Proposed configuration (subject to implementation)

- `FDROID_ADMIN_PORT`: unset/empty = shared listener; otherwise a valid nonprivileged TCP port distinct from the public listener (example 8081).
- Docker Compose / TrueNAS Custom App: retain the existing public port mapping and add an optional admin mapping only when separate-port mode is enabled. Example host ports 18091 for public access and 18092 for private administration.
- TrueNAS catalog: optional separate administration port in Network Configuration; document the private access recommendation and how to reach the admin UI in each mode.
- Invalid or conflicting port configuration must fail startup clearly instead of silently falling back to a public administration route.

### Acceptance

1. Shared mode: public catalog and /admin/ accessible on the original port; anonymous admin access returns 401.
2. Isolated mode: public routes remain accessible, every administration route on the public port returns 404 (including authenticated requests and POST).
3. Admin port: authorized management works, unauthorized requests fail, CSRF is enforced, and the public APK routes are not served.
4. Both listeners share one worker and one configuration; neither mode creates another signing identity or changes the public repository URL.
5. Restart and switch modes while retaining data; verify public APK delivery and signed indexes, admin settings and scheduler persistence.
6. Verify both modes through actual HTTP requests in Docker CI, then verify private admin access and public reverse-proxy isolation on TrueNAS.

### Additional hardening to evaluate

Explicit administrative disable switch, optional LAN/VPN address restrictions, session/logout improvements and audit logging. These are separate follow-up decisions, not prerequisites for implementing the required port isolation. Use HTTPS for administrative access when crossing a trusted local boundary.

## Licensing

Keep third-party notices and required source materials in the release workflow. The proposed noncommercial licensing of project-owned code remains a separate decision; existing GPL releases retain their terms. Avoid unnecessary repeated audits.

## Final audit follow-up (RC.6 CONDITIONAL GO)

| Task | Scope | Status |
| --- | --- | --- |
| SEC-005 | F-03 bounded filename filter matching | rc.6.1.1 full CI and publication passed |
| UI-002 | F-06 single variant editor | rc.6.1.1 full CI and publication passed |
| DOCS-002 | F-02 registry writer controls and F-05 common description | rc.6.1 documentation updated; operational confirmation pending |
| SEC-006 | F-01 residual parser/key boundary | maintainer explicitly accepted stated 2.1.0 residual risks on 2026-12-06; stronger privilege separation planned for 2.2 |
| INSTALL-003 | F-04 private admin, exact stable image and Android acceptance | RC.6.1.1 private listener verified; maintainer confirmed no internet exposure and password rotation; exact 2.1.0 and physical Android pending |

The 2.1.0 numeric candidate build is authorized, not publication. Stable release remains blocked until exact candidate acceptance (including review of its scan and physical Android), registry write-control confirmation and explicit publication approval.

## 2.2.0 image-size optimization

Baseline: 2.1.1-rc.2.1 on TrueNAS, amd64, source revision 4cd481b643a097774a8d1cbbcc9d7c0918f0b378, Docker image size 1,373,347,880 bytes, 436 installed Debian packages. Package Installed-Size and Docker image size are distinct metrics. Retain the single container, current storage layout, signing identity, existing signature and security checks, and exact corresponding-source publication. Do not remove individual package files to disguise dependencies from dpkg or the vulnerability scanner.

| Task | Scope | Status |
| --- | --- | --- |
| SIZE-001 | Source and Dockerfile inventory | Done |
| SIZE-002 | Actual image and package inventory | Done |
| SIZE-003A | Prefer Munkres instead of SciPy for FontTools | alpha.1.1 CI and publication PASS; 1,274,319,307 bytes, 436 packages; 99,028,573 bytes smaller than baseline (7.21%) |
| SIZE-003B | Headless-compatible APKSigner dependency-only Debian repack | alpha.2 verification PASS; 1,008,812,624 bytes, 352 packages; 364,535,256 bytes below baseline (26.54%); publication failed with GitHub API 403; alpha.3.1 subsequently published successfully |
| SIZE-004 | Parser-only Androguard dependency profile | alpha.3.1 CI and publication PASS; 777,611,025 bytes, 262 packages; 595,736,855 bytes saved (43.38%); 145 HIGH and 8 CRITICAL unfixed findings |
| SIZE-005 | Separate Java compilation and package original matching jarsigner launcher | alpha.4.1 CI and publication PASS; 681,373,586 bytes, 261 packages; 691,974,294 bytes saved (50.38%); 145 HIGH and 8 CRITICAL unfixed findings |
| SIZE-006 | Exclude two Unicode conformance-test files using explicit dpkg rules | alpha.5 verification PASS; 666,533,177 bytes, 261 packages; 706,814,703 bytes saved (51.47%); publication blocked twice by anonymous REST HTTP 403 |
| SIZE-007 | Compare exact images; scanner source identity, public asset availability, TrueNAS/Android acceptance | alpha.5.1 CI and publication PASS; 666,525,088 bytes, 261 packages; exact Trivy source identities and anonymous source asset availability verified. Maintainer confirmed container runs; physical acceptance remains incomplete |

Use separate versioned experiments and retain the existing CI tests and publication gates. The 600–800 MB target is exploratory, not a guaranteed result. Never update latest with a development prerelease.

## ICON-002 — compiled VectorDrawable gradients

BookFetch Android v1.1.0 uses adaptive vector icons with linear gradient fill colors, which the existing solid-color renderer rejects. Alpha.6 adds bounded linear gradients in the confined worker, increments the icon schema to rebuild retained APK icons once, and extends signed fixture integration coverage. Real BookFetch APK acceptance and complete CI pending. No new dependencies or change to signing/rollback policy.
