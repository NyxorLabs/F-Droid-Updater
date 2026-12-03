# F-Droid Updater 2.0.0 — release decision record

Status: technical evidence consolidated; manual release review pending. Binary publication is not approved.

## Exact candidate

- Source revision: `71d28f7459d967338d031c47e01bea6c703181a1`.
- Stable CI: https://github.com/NyxorLabs/F-Droid-Updater/actions/runs/47112717242
- Saved tested images: artifact 15724900265, SHA256 of artifact ZIP d59350d3621194625b01bd889f478e9ab7c792d0ccec639c16aff09c01bb4e71.
- Saved image tar SHA256: d9fb8600c318d264e7ac841d6bb10094c4805a9234bed490511bae59802dad9d.
- Updater local image ID: sha256:49f93c32e3fa79ae82dee2c5a7baa4a54a9b847b6e54c09c99af4f52d956139b.
- Web local image ID: sha256:90d62461697e951e41f57e222285e019afc2dd499dbc7e7c5572e2e0fb74a1fc.
- These IDs are not GHCR registry manifest digests. Keep the saved candidate until the distribution decision; Actions artifacts expire.

## Evidence completed

- Functional CI, isolated real APK/signed repository integration, Compose and web tests passed.
- Runtime package and installed notice contents match the reviewed RC candidate: 434 Debian and 71 Alpine binary packages.
- Two additional Debian source versions and seven Alpine recipe versions in the base rootfs were reviewed.
- All 302 Debian source versions and 972 distinct file identities were downloaded and checked, including DSC-declared SHA256 for declared payloads. Extra Snapshot-only records have observed SHA256, not DSC-declared SHA256. Signatures on DSC files were not authenticated.
- Alpine literal checksum lists, four Nginx source archives and 76 registry crates verified; 246 unique notice candidates collected.
- Trivy available-fix gate passed; 197 HIGH and 15 CRITICAL findings remain in updater. This is not a vulnerability-free release.
- The consolidated archive includes the exact stable project source and separate, correctly labeled historical review evidence.

## Material release blockers

| Item | Required evidence | Status |
| --- | --- | --- |
| Complete corresponding source | Exact build definitions and all distributed layers, including earlier historical base inputs and Nginx build/vendor provenance | Pending |
| License and notices | Original copyright and applicable terms, file-level scope, notice exceptions and any missing texts | Pending |
| Durable source distribution | Clear public directions, free access to exact corresponding sources and fallback copies/availability maintenance | Pending |
| Rights | Confirm contribution and redistribution rights; mirrored APKs separately | Pending |
| Prior public images | Review or remediate source availability and notices for their actual digests, not the separate RC audit candidate | Pending |
| Stable publication | Approved source offer linked to the exact promoted registry manifest digests; no rebuild | Pending |

The automated source review is now complete for the identified inventory, not proof of exhaustive legal compliance. A maintainer's explicit decision is needed. A signature or checkbox cannot itself resolve missing evidence.

## Distribution choices

1. Preserve and promote the tested binary candidate only after the blockers are resolved, publishing the corresponding-source offer and binding actual registry digests.
2. If the binary distribution obligations cannot be resolved, choose a source-only release or local build workflow explicitly. This changes installation instructions and requires its own review, but avoids promising a ready-made container distribution that is not supported by the evidence. It does not remediate earlier published images automatically.

Do not publish the preliminary archive as though it is a complete source offer, merge unapproved publishing changes, or replace the tested candidate with a fresh build. Do not copy private repository signing keys, tokens or local operational data to GitHub.

## Latest confirmed results — 3 December 2026

- Stable archive was saved and verified by the maintainer on host web at /root/fdroid-release-candidates/2.0.0. The archive is 523 MiB; working RC.3.4 and rollback RC.3.2 remain available. No deployment took place.
- GitHub draft release 467834017 targets the exact tested source revision. Run 47127505770 succeeded and attached the provenance supplement and its checksums, increasing the draft to eight assets. Debian 1/1 and Nginx 8/8 base diff IDs match the stable prefix. Debian's 78 package/version records match the official amd64 rootfs manifest. The same-version Debian http-serde notice and matching crate revision/checksum are retained. The official image config IDs are separately established; the original ambiguous base Id fields were not rewritten.
- [SOURCE-ACCESS-2.0.0.md](SOURCE-ACCESS-2.0.0.md) describes the actual draft file layout, checksum verification and future public access/fallback policy. It is not a claim that the source offer is complete or already public.

No new broad audit is required merely to repeat these results. The owner must decide whether to pursue public binary distribution (resolve the remaining concrete blockers and establish durable access) or source-only distribution/local builds (prepare a separate reviewed installation path). Existing RC distribution obligations remain in either case. An explicit decision on the intended distribution model and rights is required; do not infer it from CI or a generic request to continue. No GHCR publication or production upgrade is authorized by this record.

## Source recovery helper

The reviewed-source retrieval helper now supports selective recovery from the exact consolidated archive, including 311 retained files verified locally offline. It is not a public source mirror. Before approving GHCR distribution, select durable fallback storage and record the actual unresolved source and rights decisions. The old RC release remains in operation and the tested stable binary archive is preserved privately. No binary push or new automated source audit has been initiated.

## Selected storage model

The maintainer chose TrueNAS /mnt/Source for private fallback storage; the release materials and exact stable images were verified after copying. The full mirror was started and then stopped. Full offline mirroring is not required as a blanket release condition: retain existing verified copies and selected fallback inputs, and use exact external official sources where applicable licenses permit. No automatic mirror resume is authorized. This resolves the storage location choice, not public source access, remaining provenance and notice questions, APK redistribution rights or approval of binary publication. No new audit, CI run or image publication is requested by this storage decision.

## Scope of redistribution and confirmed selective backup

The tested source revision's runtime Dockerfile copies only the project VERSION, updater modules and project license/notice files on top of the installed Debian dependencies. Dockerfile.web copies the landing page and Nginx configuration on top of the Alpine image. .dockerignore excludes *.apk, private data and legacy-copy. apps.example.yml is used for testing, not copied into the runtime stage. The build definitions do not package the mirrored Android v2rayNG or Lagrange Reader applications; their downloads occur during operation. The permission to distribute the generic updater and the operator's right to redistribute individual APKs are separate decisions. This inspection is of the build definitions, not an exhaustive independent scan of every layer. The APK license/signature and source obligations of an existing public repository remain separate; this finding does not authorize them.

The maintainer's console confirms 311/311 retained files restored and verified (302 DSC records plus nine retained dependency archives). The optional full mirror then verified 125 additional Alpine files before manual interruption. A total of 436 successful file records is evidenced by the log; there is no completed full-mirror report. Keep these copies. Do not restart the bulk mirror.

## Owner decision required

The chosen model is public GHCR images, GitHub project source/release materials, exact official external sources when applicable conditions permit, and selective fallback on TrueNAS. The maintainer must explicitly confirm that they own or have sufficient rights to license the project contributions under GPL-3.0-only. Such confirmation covers project code, not third-party dependencies, and cannot cure any missing corresponding source or copyright notices. The remaining dependency review and actual public source access must be resolved separately before promoting binaries. No blanket permission to redistribute APKs is inferred. No additional automated audit or publication is triggered by this documentation update.

## Maintainer ownership statement — 3 December 2026

The maintainer explicitly stated that F-Droid Updater is entirely their own project. Record this as the maintainer's ownership assertion for project-owned code, alongside the previously selected GPL-3.0 license and the project's GPL-3.0-only license file. This is not independent proof of title, a claim of ownership of third-party components, or confirmation that all third-party distribution obligations have been satisfied. The intended distribution model remains public GitHub source and GHCR binaries with version-specific source materials and selective fallback storage. Outstanding corresponding-source and notice completeness, public access, and earlier distribution remediation must still be addressed. No binary push, rebuild, or change to the tested candidate is authorized by this record alone.

## Operative release criteria — simplified maintainer decision, 3 December 2026

This section supersedes earlier pending owner decisions and broad investigation tasks above, while preserving the original evidence. The maintainer confirmed the GPL-3.0-only project license, ownership of project code, the public GHCR/GitHub distribution model and selective TrueNAS fallback. The maintainer agreed to restrict remaining work to actual redistribution obligations. This is not yet a binary publication approval.

### Required outcomes for this candidate

1. **Project source:** the exact tested revision, build/install definitions, project license and copyright notices are already identified and retained. Publish version-specific access to them. Do not change the tested source revision or rebuild the candidate.
2. **Third-party notices:** retain the applicable original copyright and license terms for distributed code. Include the same-version Debian http-serde notice and matching license terms already preserved in the provenance supplement; label its downstream origin accurately. Use existing package inventories, notices and retained inputs to resolve only concrete scope questions for ca-certificates, ft2demos and posixtz. Build-only material that is not distributed or incorporated does not automatically require a binary redistribution notice, but required corresponding build scripts and inputs must remain obtainable.
3. **Corresponding source:** provide exact corresponding source (including required patches and build/install scripts) for each distributed component whose license requires it. Use existing verified source references and retained files rather than repeat the audit. GPLv3/AGPLv3 section 6(d) permits equivalent access from another server with clear directions next to the object code and continuing distributor responsibility. GPLv2 section 3 and applicable LGPL variants must be handled under their own terms; do not assume third-party links alone satisfy the same-place rule. Identify the affected exact package versions from existing notices and inventories, and provide an equivalent source download arrangement for those components before distributing the images. A free public download is not itself an exception. See https://www.gnu.org/licenses/old-licenses/gpl-2.0.html#section3 and https://www.gnu.org/licenses/gpl-3.0.html#section6 .
4. **Public delivery:** make the version-specific source materials, notices and applicable corresponding-source downloads publicly accessible without credentials or additional charge; provide clear directions adjacent to the binary distribution, and keep the sources available for the required period. Existing verified copies are fallback material, not proof of public availability. If an exact necessary file is missing, recover that specific file or suspend the affected distribution. Never publish private signing keys, tokens or operational data.
5. **Promote:** only after the above outcomes are met, publish the saved tested images and verify their registry manifests/config IDs against the preserved candidate. Record actual digests and complete the bilingual release description. The source offer must be live before the public image push.

### Not standalone release requirements

A complete offline mirror, exhaustive cryptographic provenance, authentication of every DSC signature, independently reproducing the entire build, a fresh SBOM or a new full source audit, and zero CVEs are not blanket GPL conditions. Retain the completed evidence without repeating it. Investigate missing build provenance only where it reveals an actual missing required source, build script or notice. Do not infer legal clearance from CI or a checksum. The existing security findings remain disclosed separately.

Previously distributed RC images require their own source/notice remediation based on their actual identities; do not relabel Stable evidence. Mirrored APK redistribution is a separate operator obligation; the tested runtime build definitions do not package the APKs. Neither topic is a reason to repeat the Stable dependency inventory. This prioritization does not extinguish any earlier distribution obligations.

No new workflow, binary build, mirror run, publication or deployment is authorized by this documentation change.

## Current hosting decision — GitHub-first

The maintainer approved GitHub Repository, GitHub Releases and GHCR as the distribution platform. TrueNAS is an optional private backup only; no new NAS copy, NAS access or full offline mirror is required for public delivery. Keep existing backups untouched. The public source offer must be self-contained in its directions and independent of private infrastructure, with exact upstream source locations used only as permitted by the relevant licenses. Required source and notice access, including applicable GPLv2/LGPLv2.x terms, remains a release condition. No candidate rebuild, image push or release publication is authorized by this hosting decision.
