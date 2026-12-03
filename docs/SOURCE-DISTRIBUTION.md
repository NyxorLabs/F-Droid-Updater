# Source distribution plan (release gate)

Decision: use versioned GitHub Release assets for the project source, notices, packaging materials, and a machine-readable exact-source index. Use verified official external archives for large third-party inputs where permitted by applicable licenses. GPLv3 section 6(d) allows equivalent copying facilities on another server with clear directions, but the distributor remains responsible for availability. See https://www.gnu.org/licenses/gpl-3.0.html#section6 and https://www.gnu.org/licenses/gpl-faq.html#SourceAndBinaryOnDifferentSites. Do not equate an HTTP response or filename with source completeness.

The source-asset draft workflow prepares a single portable bundle for the reviewed RC candidate, reusing runs 46939748615, 46941562816 and 47016789232. It records checksum and verification scope, retains the project archive, four Nginx inputs plus packaging and four exception archives, and includes the collected notice texts and pinned recipes. It makes no release and pushes no images.

## Required before stable

- Review remaining file-level notice/provenance questions and the four exceptions, including original http-serde license texts; record explicit human review.
- Record actual base image build definitions and all shipped layers, including packages removed by upgrades.
- Build stable 2.0.0 once with a version-specific source link and no publication. Confirm exact dependency/source identity, rerun functional and security tests; if dependencies differ, update source and notice records. A reviewed RC image is not the stable image.
- Prepare the actual stable source assets, then make the complete source offer public without login and bind it to the two final image digests. Verify all required corresponding sources, not just HTTP range availability. Retain fallback copies for unavailable external sources, and monitor links for the required distribution period.
- Only publish those exact tested stable image bytes, not a rebuild. Confirm redistribution rights and notices separately for mirrored APKs.
- Review earlier published RC images against their exact digests and provide or remediate their own corresponding source offers. Do not attach this review candidate's manifest to different binary images.

The current candidate is not the production RC.3.4 image. The artifact is preliminary, expires after 30 days, and cannot be advertised as a completed public source offer. No public release or stable publishing is authorized by CI success alone.

## Operational maintenance

Use version-specific releases, immutable source commit references, exact digests, and a manifest of external locations. Keep the release assets as long as required and do not delete while distributing the associated binaries. A broken or changed source location must trigger repair or a distribution review, not a silent success. Keep private signing keys, tokens and operator data out of source bundles.

## Stable candidate branch

The release/stable-2.0.0 branch prepares version 2.0.0 without pushing registry images. The workflow loads the previous audited base digests, builds the candidate once, tests it, compares exact package inventories and notice archive contents, and saves the images and new evidence. A matching inventory does not establish exact source completeness. The version-specific release link will work only once the release materials are publicly available; do not deploy the candidate before this gate is satisfied. Existing server Compose overrides and data must not be overwritten. Previously published RC images still require a separate remediation review.

## Stable CI result and base layer supplement

Run 47112717242 passed the complete functional and security gates; the final package inventories and installed notice contents match the reviewed RC candidate with zero differences. The updater scan reported 197 HIGH and 15 CRITICAL findings, with no findings blocking the available-fix gate. Stable images are preserved in artifact 15724900265, evidence in 15724485607. The stable source revision is 71d28f7459d967338d031c47e01bea6c703181a1. The base inventories include two older Debian source versions and seven older Alpine source records absent from the final installed package lists. The independent stable-source-review branch reviews those additions and captures the original base image notices. It binds a separate draft to the tested stable image IDs, preserving the original RC bundle without relabeling its image identities. No stable candidate rebuild or publication is performed. This does not resolve all historical layers or all corresponding-source obligations.

## Full Debian file verification and release decision

Run 47115435554 found the two extra Debian source versions and seven Alpine recipe versions and verified their availability/checksum lists. The stable source draft (artifact 15724521634) includes the base notices. Its outer tar SHA256 is abdc34cc5b5c845993b927ba69fc4f597b2d34483774e923a4409ab18bbcff7d; all 39 inner file hashes were checked. The stable and base Debian records contain 302 source package versions, 975 file entries and 972 distinct Snapshot identities. The next workflow verifies the complete file bytes, checking Snapshot SHA1, exact DSC source/version and SHA256/size for each declared source file. It retains DSC files and reports, not the large downloaded archives, and does not authenticate DSC signatures. Four bounded shards run at most two at a time; missing or changed files fail the gate. No images are rebuilt. Previous base review is manual-only.

After this run, do not treat additional automated audits as a substitute for the release decision. A human maintainer must review file-level notices and actual layer/build inputs, address outstanding provenance and license issues, confirm rights, ensure continuing source availability, and explicitly approve the release. The existing public RC images need their own remediation. If the remaining issues cannot be resolved, keep binary publication disabled; a source-only distribution or a different dependency/base strategy is an explicit alternative, not an automatic change. No source draft or successful CI run is a legal clearance.

## Debian verification retry

Run 47117523479 verified 286/302 source versions and 918/972 distinct file identities. Eight failures were caused by matching Snapshot filenames instead of DSC hash identities (including extra Git archives), and eight reported downloaded SHA1 mismatch. The retry resolves DSC names against their declared SHA1 and SHA256, verifies extra Snapshot-only records against their SHA1 separately, and retries failed downloads up to three times with name-qualified and hash-only URLs. It preserves prior successes and DSC files; a mismatch is never accepted. Extra Snapshot files have no DSC SHA256 assertion; their observed SHA256 is recorded. No signature authentication or publication approval is implied.

## Consolidated technical source review — 2.0.0

Run 47119658292 passed all 23 tests and resolved the 16 remaining Debian source checks. Final coverage: 302/302 source versions and 972/972 unique Snapshot identities. Five downloads required a second attempt. The two Snapshot-only additional records are checked against SHA1 and carry observed SHA256 rather than DSC-declared SHA256. No DSC signature authentication is claimed.

The consolidated archive was assembled from downloaded artifacts 15724521634 (SHA256 9ecc7ad83d33ea50a900328ce6a0520f20d5ee70169b4ce4d9b18b0e75fd649d) and 15729495669 (SHA256 07dba8183b97fc34dff11517d02d59557a65673f51c5b8e2738c8862e5cbdb90). Their hashes match GitHub metadata. All internal checksums, retained DSC files, exact package/file identity coverage and stable manifest binding were checked locally. The consolidated archive is `fdroid-source-review-2.0.0.tar.gz`, 8943946 bytes, SHA256 17c305208debe9e603d5b252c5e06794c12c0b2fc896dbbbe387be59147f42a2. It contains 348 checksummed files plus the checksum list and 1426 source index records, including the base-layer additions and 302 retained DSC files. The archive is delivered separately to the maintainer; it has not been uploaded to GitHub Releases. Its original RC review archive is preserved unchanged as third-party evidence; it does not identify previously distributed RC binaries.

See [RELEASE-REVIEW-2.0.0.md](RELEASE-REVIEW-2.0.0.md) for the concrete maintainer decision. No additional automated source download is scheduled; no image rebuild or publication is authorized by this result.

## Unpublished release draft

A separate workflow prepares a GitHub Release draft for the exact stable revision 71d28f7459d967338d031c47e01bea6c703181a1, with source review attachments and explicit unresolved notices. It refuses to modify any existing release or tag, does not upload binaries, and never publishes the draft. The attachments are not a completed source offer. See [manual notice findings](MANUAL-NOTICE-REVIEW-2.0.0.md). The draft helps preserve materials outside Actions retention; the saved candidate image archive still needs independent preservation. Do not publish until the documented release blockers are resolved.

## Draft confirmed and binary preservation

Run 47122711475 created unpublished release draft 467834017 with six review assets at the exact tested source revision. The source materials are retained in the draft; the binary archive remains an expiring Actions artifact. See [RELEASE-PROMOTION.md](RELEASE-PROMOTION.md) for private local preservation and the gated promotion procedure. No new source-audit workflow, image load or public push is performed.
