# Licensing and distribution

## Scope

Project-owned F-Droid Updater code is offered under GPL-3.0-only (GNU GPL version 3, not automatically later versions). The project does not claim copyright in third-party software. The selected license permits commercial use, modification, and redistribution subject to its conditions. Preserve upstream notices and the license text; no warranty is offered as specified in the license.

The main branch history reviewed on 2026-12-02 contained 30 commits attributed to NyxorLabs; the first commit contained only README.md, and alpha.1 documented a new implementation. This is a useful provenance check, not proof of copyright ownership or absence of copied third-party code. The rights holder must confirm that they can license all contributions and any reused material before release.

## AGPL combination

The updater imports fdroidserver Python modules, rather than solely invoking an independent executable. Treat the combined updater conservatively as a GPLv3/AGPLv3 combination under section 13 of both licenses. GPLv3 continues to govern our code; AGPLv3 governs fdroidserver and the additional network-interaction source requirement applies to the combined work where applicable. Do not relabel fdroidserver as GPL-only. Nginx and other independent command-line tools retain their own licenses.

For network deployments provide a prominent, accessible source offer for the exact deployed combined version, including required corresponding sources, without charge. The existing generic GitHub link is useful but does not by itself establish that the exact combined corresponding source is available.

## Release gate for container distribution (not yet satisfied)

Before publishing a new stable image:

1. Generate a package inventory for both exact runtime image digests, including binary package versions, source package names and versions, applicable licenses and notices, and base image provenance.
2. Review exact package copyright/license files, including dependencies and bundled code; retain notices in the images and distribution materials.
3. Establish free, equivalent access to the exact corresponding source required by GPL/AGPL and other applicable licenses for distributed binaries, including Debian/Alpine source versions, downstream patches, and scripts to build/install them. Preserve the source archives or verified immutable source locations for as long as required. A mutable upstream link or the project's Git repository alone is insufficient.
4. Bind the release manifest, corresponding source offer and build commit to both published image digests. Provide clear directions beside the image distribution and a prominent source link on deployed network-facing pages. Verify the source downloads are available and correspond to the actual binaries.
5. Check redistribution rights and notices separately for any APKs the operator mirrors. Do not publish private signing keys, tokens or local data as part of corresponding source.

Useful official references:

- GPLv3, sections 5, 6 and 13: https://www.gnu.org/licenses/gpl-3.0.html
- AGPLv3, section 13: https://www.gnu.org/licenses/agpl-3.0.html
- GNU compatibility guidance: https://www.gnu.org/licenses/license-compatibility.html
- GNU FAQ: https://www.gnu.org/licenses/gpl-faq.html
- Debian source package index: https://packages.debian.org/source/trixie/
- Alpine packaging source: https://gitlab.alpinelinux.org/alpine/aports

The preliminary review found no obvious incompatibility among the principal dependencies when used as described. It is not a complete review of all transitive package licenses or an independent legal opinion. Do not treat the license file or this checklist as proof of full binary distribution compliance.

## Automated inventory rehearsal

The separate Runtime license audit workflow builds local candidate images on release/gpl-3.0, resolving the base image tags to registry digests before each build. It records the project revision, exact local image IDs, layer IDs, binary/source package metadata, available notices and a Git archive of the project source. It uploads review evidence, not images, and has no package-write permission. Run scripts/license-inventory.sh with two already-built clean images and an empty output directory to repeat locally. Do not mount production data. The source candidate list is intentionally marked unverified; Debian Snapshot lookup URLs and Alpine aports commit pointers do not establish corresponding-source availability. GitHub Actions artifacts expire and are not the durable public source offer. A future stable publication must use the exact audited images rather than rebuilding after review, and must bind registry manifest digests to the completed source offer.

## Source lookup and publication guard

The audit now resolves archive-local copyright symlinks and queries Debian Snapshot for exact source package/version pairs. The principal packages get a one-byte HTTP range probe for each listed source file. Metadata lookups are serial and rate-limited, with a time budget and circuit breaker. An unavailable service is recorded, never interpreted as success. The resulting debian-source-lookup.json distinguishes listed files, reachable range responses, failures and unchecked entries. Full source downloads, authenticity and completeness checks, Alpine sources and durable distribution remain separate work. The previous main CI publish job is explicitly disabled in this licensing branch; merging it must not accidentally re-publish an existing version or publish a new image before source review. Re-enable distribution only through a workflow that promotes the exact reviewed images with a complete corresponding-source offer.

## Alpine provenance and visible project source link

The Alpine checker downloads bounded APKBUILD files at recorded aports commits and records their SHA-256, literal package version and comparison with the installed package version. It never evaluates remote shell code. A matching recipe does not prove availability of upstream archives, patches or the complete corresponding source. Nginx packages without recorded commits are flagged for separate investigation against official packaging and container build definitions. The source-prep branch runs the Alpine review independently so the existing Debian audit can finish without cancellation; this is not a combined release review. The web image accepts SOURCE_REVISION (a 40-character lowercase Git SHA) to embed a static localized project-source link to that exact revision. For manual builds without this argument the link points to the project repository. The link does not replace a complete corresponding-source offer for the combined deployment; add the reviewed release-specific offer before publishing stable images.

## Combined review and image preservation

The first Debian audit (run 46912583701) found metadata for all 300 distinct source package/version pairs; eight principal packages passed range probes, 292 were listed without probes. All 434 copyright paths resolved. The first independent Alpine audit (46913505719) stopped after eight lookup failures, leaving 51 candidates unchecked. GitHub Actions success describes the execution, not license compliance.

The Alpine checker now tries the official alpinelinux/aports GitHub mirror at the exact recorded commit, falling back to the official GitLab repository. Missing-commit packages remain separately recorded even when the network circuit breaker opens. Nginx packaging tag 1.30.8-1 was found at commit 75d67b27b6adcc57b87f6ef51a74881683aeddf5 in nginx/pkg-oss; this is a lead for the previously audited 1.30.8-r1 package, not proof of the complete source of all Nginx modules.

The combined audit collects both distributions from one pair of candidate images and saves those exact local images with checksums in a separate short-lived Actions artifact. These artifacts are restricted review materials, not stable GHCR releases or a durable public source offer. Before promotion, validate archive checksums, load and verify image IDs, run the full release tests and vulnerability scans, confirm corresponding source and notices, and bind final registry digests to the reviewed artifacts. Never rebuild a candidate after approval. No package publication is performed by this workflow.

## Source review of preserved audit candidates

Run 46927150975 produced 300 Debian source package records (292 metadata-only, eight range-reachable), 434 resolved copyright paths, 53 Alpine version-matched recipes and six Nginx records without build commits. Its preserved images artifact 15632058241 is 548210895 bytes; evidence artifact 15631948303 binds the checksums. The source-review workflow consumes only the existing evidence artifact; it does not rebuild or publish images. It verifies checksums, checks the exact six Nginx package versions against a reviewed packaging revision and downloads the four referenced upstream archives with SHA512 checks from that revision. The ACME vendor tree is generated from cargo vendor --locked and still requires review, as do the exact base image build definition, notices, and Alpine archives/patches. The Debian probe checks range availability for all distinct file hashes under a time budget; it does not verify complete downloads. Outputs are temporary review materials, not a public source offer. The candidate version remains RC.3.4; a stable version has not yet been built or approved.

## Source input verification

Run 46931909157 completed with all 968 distinct Debian source file identities range-reachable, all six Nginx package versions matched, and four Nginx/ACME/njs/QuickJS archives SHA512-verified. The review was bound to the saved RC.3.4 candidate checksums. The remaining-input workflow reuses these reports rather than repeating the Debian probes. It checks literal sha512sums entries in the exact Alpine recipes against pinned aports files and the audited Alpine release's official distfiles mirror, and checks crates.io source archives against the verified ACME Cargo.lock. It never evaluates upstream shell or build code. It reports per-package progress and bounded failures. Successful checksum-listed input verification still requires comparison with all build inputs, file-specific licenses and notices, and durable source availability. Crate license review and vendor tree provenance remain separate. The original source-review workflow is now manual-only to avoid repeating the long Debian pass; its probe script emits progress every 25 files. No images are rebuilt or published by the new workflow.

## Four Alpine input exceptions

Run 46935366364 verified 49 Alpine checksum lists and 76 registry crates; ACME itself is the local workspace package. Four Alpine records require targeted review: alpine-base is a meta recipe generating release metadata without external source files; alpine-keys and musl use literal source filenames with @ or a leading underscore; libyuv explicitly checks concatenated sorted regular-file content instead of the nondeterministic upstream tarball bytes. The follow-up checker accepts those literal names, recognizes only the exact reviewed meta recipe and verifies the exact libyuv recipe's content hash without extracting or executing files. A separate workflow consumes previous evidence and retries only these four records. The remaining-source workflow is manual-only to avoid duplicate audits. All results remain preliminary; license notices, full source-list coverage, base image provenance and a durable public source offer are still required.

## Consolidated review and restored-image validation

Run 46935807952 resolved all four Alpine exceptions (18 tests passed). The consolidation workflow verifies the checksums, candidate revision and archive bindings across the four evidence sets, validates coverage and creates a single preliminary manifest with the original reports. A separate job restores the saved RC.3.4 images, compares their image IDs and layer lists with the audit inventory, performs isolated runtime and HTTP smoke tests, and reruns the vulnerability gate. It does not rebuild or publish images. The previous exception workflow is manual-only. This is not a complete license clearance: file-level notices, complete build inputs, durable source distribution and stable-version review remain necessary.

## Source notice collection

Run 46939748615 successfully consolidated the reports, restored the exact candidate images and passed isolated smoke tests and the vulnerability gate. The updater still reported 195 HIGH and 15 CRITICAL findings; the gate checks findings with available fixes, not absence of vulnerabilities. The consolidated evidence is artifact 15637831654. The new source-notices workflow validates that bundle and collects candidate license and copyright texts from checksum-matched Alpine, Nginx and Rust archives without unpacking or executing upstream code. It records text hashes, original paths, Cargo metadata and gaps. Filename-based collection is not a comprehensive file-level review: patches, nonarchive source inputs, license-file paths, headers, installed scope and all missing texts require review. The previous consolidation workflow is now manual-only to avoid duplicate scans. Publication remains disabled.

## Remaining notice exceptions

See [NOTICE-REVIEW.md](NOTICE-REVIEW.md) for the four missing named notice archives and observed installed-package boundaries. Run 46941562816 collected 246 unique notice texts; 131 of 135 archives had named notice candidates. The follow-up retains the four exact source archives for header inspection and manual review instead of repeating all downloads. This is not a completed corresponding-source offer.

## Source distribution draft

Run 47016789232 preserved the four notice-gap archives and found 126 files with possible notice lines across 228 regular files. This is not a closure of the notice gaps. See [SOURCE-DISTRIBUTION.md](SOURCE-DISTRIBUTION.md) for the concrete release-asset plan. The new workflow prepares a portable source asset draft from the reviewed candidate materials without publication. Prior exception collection is manual-only.
