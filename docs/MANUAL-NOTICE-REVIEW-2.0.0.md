# Targeted manual notice review

Examined the retained checksum-verified source archives in the consolidated stable review bundle. Findings below concern the exact archives, not an exhaustive audit.

| Input | Observed evidence | Remaining obligation |
| --- | --- | --- |
| ca-certificates-20261020 | c_rehash.c identifies Timo Teräs (2013–2014) and MIT, with a link to the full terms. certdata.txt begins with the MPL-2.0 source notice. README describes Mozilla NSS data and utilities. | Preserve original notices and applicable full license texts; verify installed file scope and certificate data handling. |
| ft2demos-2.14.3 | Top-level README identifies demo programs. mac/README refers to FreeType terms; mac/getargv.c contains Stichting Mathematisch Centrum copyright (1991–2026) and its own permission/warranty notice. | Preserve actual notices for any distributed or incorporated code. Separate demos package absent from final inventory is not proof of no contribution to shipped files. |
| posixtz-0.5 | posixtz.c names Denys Vlasenko (2010), Natanael Copa (2011) and GNU Library GPL version 2 or later. posixtz.lua names H. Andrew Latchman (2011) but the header does not state a license. | Do not treat this entire build input as public domain. Confirm Lua licensing and installed/build scope. |
| http-serde 2.1.1 | Cargo.toml and Cargo.toml.orig declare Apache-2.0 OR MIT, author Kornel, upstream GitLab project. .cargo_vcs_info.json records c2403fb3d64bc0db31a05ca5d340ff82686163b1. No standalone license file or copyright header was found in the crate. | Exact upstream revision could not be opened during review. Obtain original notices / terms from that revision or upstream maintainer; do not invent copyright attribution. |

## Base provenance

The official Debian image documentation points to debuerreotype/docker-debian-artifacts and its architecture-specific rootfs manifests and snapshot epochs. These are provenance leads, not a confirmed match to the audited base digest. Preserve the actual pinned base metadata and verify exact build inputs. Nginx package version matching and vendor crate verification do not establish binary build provenance.

Official references:
- https://github.com/docker-library/docs/blob/master/debian/README.md
- https://github.com/debuerreotype/docker-debian-artifacts
- https://gitlab.com/kornelski/http-serde/-/tree/c2403fb3d64bc0db31a05ca5d340ff82686163b1

This review documents concrete findings without clearing unresolved rights or license obligations.

## Same-version Debian notice discovered

The copyright record of rust-http-serde 2.1.1-1 in Debian Sources identifies Kornel (2020–2024) and Apache-2.0 or MIT. Its cargo checksum and recorded VCS revision both match the audited crate. This is an independently identifiable downstream notice, not an original upstream LICENSE file. The targeted supplement preserves this record and the license texts alongside official image build definitions and exact platform-layer checks. See [RELEASE-PROVENANCE-SUPPLEMENT.md](RELEASE-PROVENANCE-SUPPLEMENT.md). The other file-level questions remain open.
