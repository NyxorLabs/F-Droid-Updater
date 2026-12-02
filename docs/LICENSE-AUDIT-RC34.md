# Runtime license inventory — 2.0.0-rc.3.4

Reviewed 2026-12-02 from the operator-provided fdroid-license-audit-rc.3.4.tar.gz. Archive SHA-256: c3e8751d65f1fb44996e75c15d5fcbac9784d72abb3d5d653babb78b8dba10ad.

## Scope and evidence

- Updater: sha256:ce739301dea33d28e7587ecad02b747a9b333caead59d03b8176fd43de7a37b2.
- Web: sha256:c17afe9b95991fc8b6c4a21dd20294b6c049eac6f6c4fc58cc646cb3b6d00e50.
- Debian: 434 binary packages, 300 distinct source package/version pairs. All 434 copyright paths resolve in the archived documentation, including symlinks. There are 300 distinct copyright texts; 342 package notices start with a machine-readable Format header, 92 do not. License fields alone are not sufficient for a legal determination.
- Alpine: 71 binary packages, 59 distinct origin/build-commit pairs, 26 distinct license labels. 53 origin/commit pairs have a recorded aports commit. Six nginx packages lack a commit. Alpine notice archive contains nginx and five module COPYRIGHT files, not a complete notice archive for all Alpine packages.

## Principal component details

| Binary | Version | Recorded principal terms |
| --- | --- | --- |
| fdroidserver | 2.4.2-1 | AGPL-3+; additional file-specific notices |
| androguard | 3.4.0~a1-17 | Apache-2.0; GUI GPL-2, specified tests/tools LGPL-3+, examples Expat |
| python3-pil | 11.1.0-5+deb13u4 | Pillow historical permission notice and additional notices |
| python3-yaml | 6.0.2-1+b2 | MIT-style permission notice |
| python3-qrcode | 8.2-1 | BSD-3-clause |
| apksigner | 35.0.2-1 | Apache-2.0 |
| aapt | 1:14~beta1-3 | Apache-2.0 and BSD-family terms |
| gnupg | 2.4.7-21+deb13u1 | GPL-3+ and component-specific terms |
| openjdk-21-jdk-headless | 21.0.13.1+2-1~deb13u1 | GPL2 with Classpath exception and other notices |
| nginx | 1.30.8-r1 | BSD-2-Clause-style notice |

Androguard's Debian copyright file explicitly lists androguard/gui/* as GPL-2, tests/test_types.py and tools/andromark.py and tools/andrototal.py as LGPL-3+. Do not assume GPL-2-only is compatible with GPL-3-only in one combined program. Verify actual installed files and import boundaries; separate components distributed together retain their own licenses. The archive alone does not establish runtime import relationships.

No preliminary incompatibility was established for the project-owned GPL-3.0-only code. This is not a complete review of every license stanza, nor an independent legal conclusion.

## Source availability

The official Debian source-package pages below list the exact audited versions and their source archives, including Debian packaging changes. These listings were confirmed; the archives were not downloaded and checked byte-for-byte.

- https://packages.debian.org/source/trixie/fdroidserver (2.4.2-1)
- https://packages.debian.org/source/trixie/androguard (3.4.0~a1-17)

For historical versions use Debian Snapshot: https://snapshot.debian.org/ . Its documented /mr/package/<package>/<version>/srcfiles API provides source file identities; verify actual files and availability, not just package names. API retrieval was not available during this review.

For Alpine use the recorded exact aports commit and origin: https://gitlab.alpinelinux.org/alpine/aports . Verify the build recipe, upstream source files, checksums and patches. For nginx and its five modules, investigate the matching official nginx packaging revision (https://github.com/nginx/pkg-oss) and official container build definition (https://github.com/nginx/docker-nginx). Do not substitute current HEAD for the exact shipped version.

A separate machine-readable inventory was generated from the uploaded archive for further source resolution. It is an inventory, not a source offer.

## Remaining release gate

1. Confirm exact corresponding source downloads for required components, retain notices and account for base-image build definitions and patches.
2. Resolve androguard file-level compatibility/import scope and missing Alpine notices and nginx build provenance.
3. Publish a durable source offer next to the binary images and a prominent source link on deployed pages, with the exact deployed version and applicable corresponding source.
4. Repeat the inventory against the actual stable candidate images before publishing them. RC.3.4 evidence cannot automatically cover a rebuild.
5. Separately verify rights to redistribute mirrored APKs.

GPLv3 section 6(d) permits equivalent access to source on third-party servers, but the distributor remains responsible for ensuring availability. See https://www.gnu.org/licenses/gpl-3.0.html and https://www.gnu.org/licenses/gpl-faq.html .

This inventory does not satisfy the binary distribution release gate described in LICENSING.md. Do not mark the stable container release as license-reviewed solely on this evidence.
