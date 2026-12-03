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
