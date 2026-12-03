# Stable image preservation and promotion

The release draft exists (ID 467834017), targets the tested project revision
`71d28f7459d967338d031c47e01bea6c703181a1`, and has six review attachments.
It is intentionally unpublished. The binary candidate archive still lives in
Actions run 47112717242, artifact 15724900265.

## 1. Preserve exact tested images

Run `bash scripts/preserve-stable-candidate.sh /root/fdroid-release-candidates/2.0.0`
on a trusted host with the authorized GitHub CLI account and at least 1 GiB
free disk. The script downloads the named artifact, verifies the independently
pinned archive digest and image ID files, validates gzip integrity, and moves
the verified result into a new private directory without overwriting an
existing one. It never loads an image or starts Docker. Do not copy signing
keys into the preservation directory. Do not attach the image archive to a
draft that might later become public inadvertently.

## 2. Resolve remaining release blockers

The completed automated audit is not exhaustive. See RELEASE-REVIEW-2.0.0.md
and MANUAL-NOTICE-REVIEW-2.0.0.md. The Debian source package rust-http-serde
2.1.1-1 is another useful reference for the exact upstream crate version:
https://sources.debian.org/src/rust-http-serde/2.1.1-1/ . Its packaging
copyright record still needs direct inspection. The upstream license URL
at the recorded revision was not accessible during review. Do not infer
full clearance from package metadata.

A maintainer must resolve the outstanding source/provenance, notices and
rights questions and approve the durable source offer. Do not change
`publication_approved` in an existing evidence file to simulate approval.
Existing public RC distributions require their own remediation. If the
obligations cannot be resolved, choose a source-only distribution explicitly
instead of bypassing these conditions.

## 3. Promotion procedure (not executed)

After actual clearance, publish the complete version-specific corresponding
source offer with free public access. Ensure the source tag identifies the
tested source revision and that the release's source URL works before
distributing binaries. Record the approved offer and evidence separately.

Restore the preserved images using `docker load` only on a trusted
release host, with enough additional storage. Verify the resulting image
IDs against the exact candidate record. The archive uses local tags
`fdroid-updater:ci` and `fdroid-web:ci`; first make sure those tags do
not belong to another active workload. Compare the restored image layers
to the stable evidence, then tag the verified image IDs for GHCR.
Do not rebuild. Check that the intended stable tags do not already exist;
do not overwrite existing releases. Push only after the explicit approval
and source offer checks, then record and verify the actual registry
manifest digests against the corresponding image configuration IDs.
A Docker local ID is not a registry manifest digest. If either upload
or verification fails, stop and inspect before continuing. Update the
release source manifest with the verified registry digests and complete
release description. Do not publish a `latest` alias without a separate
decision. Only then plan the production backup, migration integrity check
and upgrade using the verified digests.

This document is a procedure, not authorization to distribute.

## Confirmed backup and revised retention policy

The exact tested image archive and review attachments have been preserved and verified on TrueNAS at /mnt/Source/F-Droid-Updater/2.0.0, in addition to the local image archive. The optional bulk mirror has been stopped by the maintainer. Keep existing copies, but do not require a complete local dependency mirror or resume bulk downloads. See SOURCE-ACCESS-2.0.0.md for the selective retention policy. The release remains unpublished pending the actual source/notice and rights requirements.

## Current hosting decision — GitHub-first

The maintainer approved GitHub Repository, GitHub Releases and GHCR as the distribution platform. TrueNAS is an optional private backup only; no new NAS copy, NAS access or full offline mirror is required for public delivery. Keep existing backups untouched. The public source offer must be self-contained in its directions and independent of private infrastructure, with exact upstream source locations used only as permitted by the relevant licenses. Required source and notice access, including applicable GPLv2/LGPLv2.x terms, remains a release condition. No candidate rebuild, image push or release publication is authorized by this hosting decision.
