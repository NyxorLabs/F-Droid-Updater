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
