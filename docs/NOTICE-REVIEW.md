# Remaining notice review (RC.3.4 audit, not stable clearance)

Run 46941562816 found 246 distinct candidate notice texts in 131 of 135 checked archives. Twenty tests passed. Four archives had no matching conventional notice filename. Exact evidence: combined artifact 15637831654 and notice artifact 15638022925.

| Archive | Evidence from exact APKBUILD / Cargo metadata | Review needed |
| --- | --- | --- |
| ca-certificates-20261020.tar.bz2 | APKBUILD e78f5987166c6ffbe23f6472e2e8f040298fe2da declares MPL-2.0 AND MIT; says a GPL-2.0-or-later script is not shipped. ca-certificates and ca-certificates-bundle are installed. | Confirm installed file scope and embedded Mozilla data and utility notices. |
| ft2demos-2.14.3.tar.xz | APKBUILD ad16b0afc1a315c4095a75ff72ebbe3cfa29b671 declares FTL OR GPL-2.0-or-later, uses demos for the Meson build, and separates usr/bin into the demos subpackage. The audited inventory contains freetype, not freetype-demos. | Verify actual library build inputs and retain FreeType license texts; absence of demos package does not prove no shared source contribution. |
| posixtz-0.5.tar.xz | APKBUILD 63faba7f731ad47f4cd60d3ff34ff1aadd49c091 declares Public-Domain for tzdata, builds posixtz and moves usr/bin and usr/sbin to the utils subpackage. tzdata-utils is absent from audited inventory. | Verify posixtz's own headers and patch notices rather than assuming the whole archive is public domain. |
| http-serde 2.1.1 | Checksum-verified Cargo metadata declares Apache-2.0 OR MIT, no license-file field. | Preserve original copyright and applicable license text; compare with exact upstream release/revision. Do not invent a copyright holder. |

The follow-up workflow preserves all four exact checksum-matched source archives, file lists and possible embedded notice lines. It is not a license clearance. A complete distribution still needs file-level notice review, exact base-image/layer build provenance, corresponding-source availability for the actual stable image, and contribution/redistribution rights confirmation. Public GHCR publication stays disabled on the review branch.

## Release decision

Avoid an unbounded sequence of audits without a release criterion. Before starting a stable candidate, review the above evidence and decide the source distribution method: retained release assets or a separately maintained public source mirror with exact manifests and ongoing availability checks. GitHub Actions artifacts expire and are not sufficient. The currently published RC images also need a corresponding-source remediation plan; a future stable release alone does not address them.

