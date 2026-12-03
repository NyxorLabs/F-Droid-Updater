# Targeted upstream evidence supplement (2.0.0)

This supplement concerns the tested candidate revision 71d28f7459d967338d031c47e01bea6c703181a1. It is not approval for distribution.

## http-serde 2.1.1

The Debian source package rust-http-serde 2.1.1-1 contains a copyright record attributing upstream work in 2020–2024 to Kornel and specifying Apache-2.0 or MIT. Its debian/cargo-checksum.json identifies the exact crate SHA256 already verified in the audit, and .cargo_vcs_info.json identifies the exact upstream revision c2403fb3d64bc0db31a05ca5d340ff82686163b1. This is a credible same-version downstream notice; it is not represented as a license file downloaded from the original GitLab revision.

References:
- https://sources.debian.org/src/rust-http-serde/2.1.1-1/debian/copyright
- https://sources.debian.org/data/main/r/rust-http-serde/2.1.1-1/debian/cargo-checksum.json
- https://sources.debian.org/data/main/r/rust-http-serde/2.1.1-1/.cargo_vcs_info.json

The workflow preserves the copyright record and applicable license terms together with its matching checksum and revision records.

## Base image provenance

Official docker-library/repo-info metadata identifies the recorded Debian and Nginx digest values as multi-platform index digests. The saved base inspect Id fields equal those index digests, whereas the official amd64 config digests differ. This discrepancy must not be hidden. The new targeted check downloads exact index/manifest/config bytes and validates each SHA256, then compares the platform rootfs diff_ids with both the original base evidence and the stable image prefix. No rebuild or Docker image pull is necessary.

The official Debian amd64 source artifact revision 865e49bb5782df1fa4b4c4d8d474e3583b67bfda contains the matching base rootfs diff ID and package manifest, snapshot epoch 1795392000, and debuerreotype version 0.17. Nginx's official image definitions point to docker-nginx revision d6e8ee84e5fa87b7279a3a25b0b6de7d55c24f3e, stable/alpine and stable/alpine-slim; the official amd64 branch installs upstream prebuilt APK packages rather than building them from pkg-oss. Preserve the exact build definitions without asserting that the internal upstream binary build is thereby proven. The official-images library metadata is pinned at f6926097e03b72308e35dc10a7788efd6888dc64. The precise debuerreotype generator revision and Alpine minirootfs build provenance still need confirmation.

The two original multi-platform digest references remain unchanged. The workflow records the verified amd64 platform manifest and config separately, preserving original evidence.

## Remaining release decision

This targeted supplement can reduce specific evidence gaps, but does not close all build inputs, file-level notices, redistribution rights, or prior published RC obligations. Stable images have been preserved on the maintainer's server at /root/fdroid-release-candidates/2.0.0; user console confirmed the archive checksum and successful preservation. No repeated broad audit, image rebuild, Docker load, container change, or public publication is performed. Keep the release in draft until a concrete approved corresponding-source offer and rights review are in place.
