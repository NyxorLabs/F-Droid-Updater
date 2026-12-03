# F-Droid Updater 2.0.0 — source access / Доступ к исходникам

**Review draft, not a public source offer / Черновик, не публичное предложение исходников.**
The files described here are presently attached to an unpublished release.
Do not distribute the binary candidate until the remaining obligations in
[RELEASE-REVIEW-2.0.0.md](RELEASE-REVIEW-2.0.0.md) have been resolved.

## Release identity / Идентификация

- Project revision: `71d28f7459d967338d031c47e01bea6c703181a1`.
- Exact project code: https://github.com/NyxorLabs/F-Droid-Updater/tree/71d28f7459d967338d031c47e01bea6c703181a1
- Planned public source location after approval: https://github.com/NyxorLabs/F-Droid-Updater/releases/tag/v2.0.0
- Project license: GPL-3.0-only. Third-party components retain their own licenses.
- The stable manifest records local image IDs. Actual registry manifest digests must be recorded and checked during the approved promotion.

## Files / Файлы

Download the following from the version-specific release once approved and available.
Скачайте эти файлы из страницы конкретной версии после согласования и публикации.

| Asset | Purpose / Назначение |
| --- | --- |
| project-source-2.0.0.tar.gz | Exact tested project source and build definitions / Исходный код и сборочные файлы |
| source-materials-2.0.0-draft.tar.gz | Package inventory, source references, retained archives, Alpine recipes, original notices / Перечень пакетов, исходники, рецепты и уведомления |
| debian-verification-2.0.0.tar.gz | Complete file verification results for 302 Debian source versions, retained DSC files / Проверка файлов Debian и оригинальные DSC |
| release-provenance-supplement-2.0.0.tar.gz | Platform manifests/configs, upstream build definitions and http-serde notice / Происхождение базовых слоёв |
| SHA256SUMS, PROVENANCE-SHA256SUMS | Attachment integrity / Контрольные суммы |

From a directory containing **all** attachments, check their integrity:

```sh
sha256sum -c SHA256SUMS
sha256sum -c PROVENANCE-SHA256SUMS
```

Unpack the verified archives into an empty working directory without root privileges.
For the source-material archive, also unpack the nested
`materials/source-materials-rc.3.4-review.tar.gz`.
The original RC evidence is intentionally unchanged; its project revision and image
IDs do not identify Stable. Only the matching third-party evidence is reused.

## Obtain particular source files / Получение исходников отдельных пакетов

### Debian

Use the final report at `debian-verification/report.json`, not the preliminary
HTTP range probe results in the older nested archive. For example, list the
source files for fdroidserver:

```sh
jq -r '.packages[] | select(.package == "fdroidserver") |
  .files[] | [.name, .url, .sha256, .bytes, .status] | @tsv' \
  debian-verification/report.json
```

Download the URL recorded for each file and compare the SHA-256 with that
record. The original DSC files are in `debian-verification/dsc/`.
Keep the source file names from the report when assembling a source package;
Snapshot may use a different alias for the same file. The report distinguishes
DSC-declared SHA256 from observed SHA256 for extra Snapshot records. DSC
signature authentication was not performed.

### Alpine, Nginx and Rust

Use `source-materials/source-index.tsv` (or JSON) from the nested archive
and `materials/base-layer-review/alpine-inputs.json` for the extra older
Alpine package versions. The corresponding APKBUILD files are preserved under
the nested archive's recipes and the base-layer-review directory.

The source index includes exact URLs, checksum algorithm, digest and retained
relative path where present. Prefer retained files when supplied; otherwise
obtain the exact external file and verify its recorded digest. For libyuv,
the compressed archive may change while the sorted source-content checksum
remains the same; follow the pinned APKBUILD and the original review record,
not a mutable latest release. Nginx and selected exception archives are retained.
The upstream Docker build definitions and registry platform identities are
preserved in the provenance supplement.

## Availability and maintenance / Доступность и обслуживание

For GPLv3 section 6(d), clear directions and equivalent public access can use
another server, but the distributor remains responsible for availability.
See https://www.gnu.org/licenses/gpl-3.0.html#section6 and
https://www.gnu.org/licenses/gpl-faq.html#SourceAndBinaryOnDifferentSites .

Before any public binary distribution, the maintainer must:
- Resolve the recorded source/build-input and notice gaps for the actual
  distributed components; not treat verified file checksums as legal clearance.
- Ensure all required files can be obtained without a private token, account,
  additional fee or expiring Actions artifact, using the release and exact
  external sources where permitted.
- Arrange enough storage and a public fallback for unavailable exact sources.
  If a required source disappears, restore access or review and suspend the
  affected distribution until access is restored.
- Keep source directions next to the binary download and bind the actual
  registry digests to the approved source manifest.
- Preserve notices and rights for each redistributed APK separately. Never
  include signing keys, credentials or private operator data in public assets.
- Provide separate remediation for earlier distributed RC images; do not
  present the Stable candidate manifest as their source identity.

After approval, report unavailable files through
https://github.com/NyxorLabs/F-Droid-Updater/issues with the release version,
component, version, URL and expected digest. Do not paste credentials.
A request channel supplements equivalent source access; it does not replace it.

На сегодня материалы находятся в закрытом черновике. Для распространения
Docker-образов требуется открытый доступ к соответствующим исходникам,
сохранение лицензионных уведомлений, резервный способ выдачи исчезнувших
исходников и подтверждение прав распространения. Настоящий документ описывает
предлагаемый порядок доступа, но сам по себе не подтверждает его полноту.

## Optional reviewed-source retrieval helper

The separately delivered consolidated archive `fdroid-source-review-2.0.0.tar.gz` (8,943,946 bytes) has SHA256 `17c305208debe9e603d5b252c5e06794c12c0b2fc896dbbbe387be59147f42a2`. It is not yet attached to the GitHub draft; the component review materials are already attached separately. Preserve the consolidated archive independently. The new helper `scripts/fetch-reviewed-source.py` requires Python 3.11+ and this exact archive. It lists reviewed components, retrieves individual files with checksum and size verification, and prefers retained copies without extracting or executing archives. Run in a private, trusted directory as an unprivileged user.

```sh
python3 scripts/fetch-reviewed-source.py fdroid-source-review-2.0.0.tar.gz --list
python3 scripts/fetch-reviewed-source.py fdroid-source-review-2.0.0.tar.gz --retained --output ./retained-sources
python3 scripts/fetch-reviewed-source.py fdroid-source-review-2.0.0.tar.gz --component debian/fdroidserver --output ./sources
```

Local test against the exact consolidated archive: 1,426 index records, 433 distinct components, 311/311 retained files restored offline with zero checksum failures; rerun verified the existing files, 311/311. The network retrieval path has not been tested end-to-end in this local session. The helper is deliberately pinned to the original consolidated archive; it does not include the later provenance supplement. It does not certify complete corresponding source, automatically mirror all dependencies, or accept changed archives even if a separate content-based verification could establish equivalence (notably libyuv). The known distinct Debian source file payloads total about 1.42 GiB; the total storage requirement for all inputs is larger and has not been measured. No additional downloads or server changes are required to use the offline test results.

Before public distribution, choose durable storage for exact fallback source copies and confirm project contribution and distribution rights. Publication is not enabled by this helper.

## TrueNAS private fallback storage — selective retention

The maintainer confirmed the NFS 4.2 mount 192.168.13.10:/mnt/NVME/Source at /mnt/Source and verified copies of the release review assets and exact candidate in /mnt/Source/F-Droid-Updater/2.0.0.

Decision (3 December 2026): use exact, checksum-verified official external source locations where the applicable licenses allow this. Keep the project's own source, required notices, retained exceptional sources and build materials, and verified candidate backups. Keep verified files already downloaded to sources/; obtain additional fallback copies selectively when necessary. A complete offline mirror of all 1,426 index records is not a mandatory release step. The maintainer started and stopped the optional mirror script; completion and the number of files retained are not established. Do not automatically resume it, delete the existing copies, or interpret an interrupted mirror as complete.

The script mirror-reviewed-sources.py remains an optional manual recovery tool, not a release gate. Keep clear version-specific public source directions, verify availability as required, provide exact replacements when links fail, and review or suspend affected binary distribution if required access cannot be restored. An NFS backup alone is not public source access. Verify each applicable license's conditions, including any source or notice materials that must accompany distribution. This storage decision does not resolve outstanding rights, source completeness or historic RC obligations.

## Confirmed draft and practical delivery — 3 December 2026

The maintainer's authenticated GitHub CLI confirms draft 467834017, tag v2.0.0, exact target 71d28f7459d967338d031c47e01bea6c703181a1 and eight attachments. All eight named files are present in the private TrueNAS review directory with matching byte sizes; earlier checksum verification is recorded separately. There are now 437 regular files under sources/ (a file count, not a claim of 437 verified source identities). The retained archives for ca-certificates 20261020-r0, freetype 2.14.3-r0 (ft2demos), tzdata 2026f-r0 (posixtz) and http-serde 2.1.1 are present. Do not fetch these again merely for review.

The maintainer has confirmed project ownership, GPL-3.0-only and the selected distribution model. See the operative release criteria in RELEASE-REVIEW-2.0.0.md. The earlier preliminary attachments remain unchanged as historical evidence. The source access document may be attached separately to the existing draft to give recipients clear directions; this does not approve binary distribution.

For the final public source offer, use the existing exact-version index and retained archives, with the provenance supplement and the applicable third-party notices. For components subject to GPLv2/LGPLv2.x, check the relevant source-delivery provisions independently of GPLv3 section 6(d). A plain external link or issue-based request channel is not assumed to be equivalent source access. Where necessary, arrange direct downloadable corresponding-source packages under the distributor's control, using only the required exact source sets and build scripts. Preserve notices required by permissive and other licenses as well. A complete mirror of all source-index records is not a blanket requirement, and no new full audit or download is planned.

The public source offer is not yet live. No new image build or push, APK redistribution authorization, or production update results from this record.

## Current hosting policy — GitHub-first

GitHub is the public distribution platform: the repository hosts project code, GitHub Releases hosts version-specific source materials, notices and necessary corresponding-source downloads, and GHCR hosts the tested images. Exact external source locations may be used where the applicable license permits and access remains available. The project must not depend on the maintainer's TrueNAS, NFS, home server, or private network for public source delivery. Existing private backups are optional and should be left intact; no bulk mirror, additional NAS storage, or public NAS service is required. This supersedes earlier storage-location requirements, not the obligation to provide the required corresponding source and notices. No binary publication approval is implied.
