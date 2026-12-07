# Licensing and distribution

F-Droid Updater project code is licensed under GPL-3.0-only. See [LICENSE](../LICENSE) and [third-party notices](../THIRD_PARTY_NOTICES.md). Third-party software and mirrored APKs retain their own licenses. The project does not grant redistribution rights for APKs.

Through 2.1.0-alpha.3 the updater imported fdroidserver (AGPL-3.0-or-later). From alpha.4 through alpha.14.1 the project invoked fdroidserver as an external CLI. Starting in alpha.15, the index-generation compatibility adapter imports fdroidserver Python modules and extends its extraction path. Signed-index verification remains independent code using OpenJDK's standard JAR APIs. Keep fdroidserver's own license and corresponding source in distributed images. The project remains GPL-3.0-only pending validation of this separation. The owner's proposed future license is PolyForm Noncommercial 1.0.0; this is a source-available license, not OSI open source. Previously distributed GPL releases retain their original terms. A separate-process boundary is relevant to licensing but not a legal certification. Confirm catalog eligibility and the applicable rights before relicensing; do not apply noncommercial terms to AGPL or other third-party code.

## Published releases

[Stable 2.0.0](https://github.com/NyxorLabs/F-Droid-Updater/releases/tag/v2.0.0) includes the exact tested source revision, both image digests, and a single [source and notice archive](https://github.com/NyxorLabs/F-Droid-Updater/releases/download/v2.0.0/third-party-sources-2.0.0.tar.gz). The archive contains source-access directions, exact dependency references, selected source downloads and applicable notices. The one-time review files and scripts are retained in Git history, not in the active development tree. The published materials are not a legal certification. Earlier RC distributions retain their own obligations.

## Development and future releases

Check licensing when introducing a dependency, prefer GPL-compatible open-source components, and update the existing THIRD_PARTY_NOTICES.md in the same change. Keep the package copyright files in the image. The single-container 2.1 architecture replaces Nginx/Alpine with Debian's python3-waitress (ZPL-2.1, GPL-compatible; bundled wasyncore has its own permissive notice). No change to the project license is needed. CI checks the installed Waitress notice and prints the actual binary/source package versions; future publication should derive the version-specific source materials from the tested image, not from a historical audit. This inventory is not itself a corresponding-source distribution.


- Keep the project license and third-party notices with the distributed code and images.
- Provide the required exact corresponding source, patches and build/install scripts for the actual distributed versions. Use official source locations only where the relevant license permits equivalent access, and maintain availability for the required period. GPLv2/LGPL variants have their own source-delivery conditions.
- Publish the version-specific source offer alongside the binaries, with clear instructions and a visible source link for network deployments where applicable.
- Build once, test and scan the exact images, then publish those images. Do not overwrite a released version with a different build.
- Do not include production configuration, credentials or signing keys in public source materials.

TrueNAS is optional private backup storage, not a public distribution requirement. Full dependency mirrors and repeated historical review workflows are not mandatory release steps.

References: [GPLv3](https://www.gnu.org/licenses/gpl-3.0.html), [GPLv2](https://www.gnu.org/licenses/old-licenses/gpl-2.0.html), [AGPLv3](https://www.gnu.org/licenses/agpl-3.0.html).

### Automated prerelease delivery (alpha.12)

The CI publishes the exact tested amd64 image only after preparing a GitHub prerelease with version-specific Debian source packages, project source and build scripts, and installed notices. Debian source identity and files are checked against the exact dpkg inventory and DSC SHA-256 checksums. The source collector runs on a disposable container, not the tested image itself or a production server. Numbered archives avoid a single oversized release asset. Existing versions are not overwritten. This automated delivery is not a legal certification; it replaces repeated manual dependency review. The project remains GPL-3.0-only.

### Icon compatibility adapter (alpha.15 and later)

The index-generation subprocess now imports fdroidserver Python modules and extends its icon extraction function before calling its CLI entry point. The earlier external-CLI-only description does not apply to this path. Preserve the GPL/AGPL-compatible source and notice obligations for the distributed combined code; do not relicense it on a noncommercial basis. The alpha.16 renderer uses Cairo, FontTools and libseccomp; include their exact installed source and notices in the version-specific release materials.

### RC.5.1 distribution review

The successful publication job of [CI run 47627917058](https://github.com/NyxorLabs/F-Droid-Updater/actions/runs/47627917058) collected 302 distinct Debian source package/version pairs from the tested image, produced two numbered Debian source archives, and published them with project-source-materials.tar.gz (project sources, installed notices, package inventory and revision/image identity). The GitHub release lists all three assets. This confirms the configured collection and publication workflow succeeded; it is not an independent file-by-file legal compliance certification. Keep GPL-3.0-only for project-owned code, preserve AGPL obligations for combined fdroidserver adapter use, and do not adopt noncommercial restrictions without a separate rights review. Stable publishing follows the same source-material collection before binary publication.

## Separate public source archive (2.1.0 Stable and later)

Each application release links to a version-matched technical prerelease, sources-vVERSION, in the [same public repository](https://github.com/NyxorLabs/F-Droid-Updater/releases). Both tags point to the exact tested source revision. The technical prerelease is never promoted to latest. No account or fee is required to download materials. The source release contains the exact numbered Debian source archives, project source/build scripts/installed notices, security-scan.json and SHA256SUMS. The publication job checks the exact revision and image identity, report hash, asset digests and anonymous access before creating the main release or publishing the image. Keep corresponding sources available for the applicable license-required period and do not delete or move them without maintaining equivalent access. Existing release assets are not removed. This is a delivery layout change, not a license change or a compliance certification.

## APKSigner headless packaging (2.2.0-alpha.2)

Debian's APKSigner package currently depends on a graphical Java runtime (see https://bugs.debian.org/1152845). The build uses APT's authenticated Debian package, modifies only the binary package's Depends, Version and Source control fields via scripts/repack-apksigner-headless.sh, and verifies that the extracted payload matches the original. The local binary version has a +nyxor1 suffix; Source explicitly retains the original Debian source package/version so dpkg-query, corresponding-source collection and vulnerability assessment can use the unmodified upstream source identity. The build script is included in the exact project source archive, and installed package copyright notices remain intact. No dummy package, forced dependency installation, or removal of package inventory is used. If upstream changes the dependency format, the build fails for review. Monitor Debian security updates and verify scanner coverage of the original source version before release.

## Androguard parser-only packaging (2.2.0-alpha.3)

The image specializes the authenticated Debian Androguard binary for APK metadata and Android resource parsing via scripts/repack-androguard-parser.sh. It changes only dependency, version and source control fields, checking the full original dependency list before modifying it. IPython, Matplotlib, NetworkX and Pydot are excluded; interactive and standalone reverse-engineering graph features are not part of F-Droid Updater's supported functionality. The entire original package payload and notices are retained and compared to the downloaded package. Source explicitly identifies the original Debian package/version for source archive collection and vulnerability assessment; the repack script is included in project source materials. Verify real APK and index behavior, package-manager consistency, and original-source scanner coverage before stable release. Do not treat the specialized binary as a general-purpose Androguard installation.

## Java build/runtime separation (2.2.0-alpha.4)

The Java builder compiles VerifyIndex and packages the original jarsigner launcher from the authenticated Debian OpenJDK JDK using scripts/package-jarsigner.sh. The runtime package fdroid-updater-jarsigner declares Source: openjdk-21 (exact original source version), depends on the exact matching Debian openjdk-21-jre-headless binary version, and includes the original Debian copyright and available manual. The runtime contains the original JRE rather than the full JDK. scripts/repack-fdroidserver-runtime.sh changes only fdroidserver dependency/version/source metadata, retains and compares its original payload, and requires the actual JRE and jarsigner package instead of a compiler. This is not a general-purpose Android build environment. The build scripts and Java source are in project source materials; Debian source collection includes the original OpenJDK and fdroidserver source versions. Validate original-source vulnerability assessment and real signing compatibility before stable publication.

Alpha.4.1 adds the original OpenJDK `jar` launcher and available manual to the same tracked runtime package (local suffix +nyxor2), with unchanged exact matching JRE dependency and original OpenJDK source identity. Both launchers are compared with the builder originals. The project still distributes no compiler in the runtime.

## Runtime data pruning (2.2.0-alpha.5)

The runtime dpkg configuration excludes exactly /usr/share/unicode/BidiTest.txt and /usr/share/unicode/BidiCharacterTest.txt at installation. These are conformance-test datasets, not runtime character-property tables. The unicode-data package remains installed and included in security scans and exact source collection. Preserve UnicodeData.txt, the installed copyright and all other Unicode resources. Do not remove package metadata, notices or libraries. The exclusion configuration is part of the published project build sources.

## Source publication and scanner verification (alpha.5.1)

Authenticated GitHub release metadata is validated separately from anonymous download access. The public repository and exact tag are checked, SHA256SUMS is downloaded anonymously and checked against the release's authenticated asset digests, and an anonymous range GET verifies each asset's availability and full size without downloading the entire archive. No binary publication is permitted if these checks fail. The Trivy report now includes the OS package inventory; scripts/verify-scanned-sources.py compares source name and exact Debian source version for all specialized packages and the JRE against the tested image's dpkg inventory. Existing fixable HIGH/CRITICAL failure policy is unchanged.
