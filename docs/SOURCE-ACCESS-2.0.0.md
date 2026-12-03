# F-Droid Updater 2.0.0 — Source access / Доступ к исходникам

Project code: GPL-3.0-only. Third-party components retain their own licenses.
Exact tested source revision: [71d28f7459d967338d031c47e01bea6c703181a1](https://github.com/NyxorLabs/F-Droid-Updater/tree/71d28f7459d967338d031c47e01bea6c703181a1).

Version-specific downloads: https://github.com/NyxorLabs/F-Droid-Updater/releases/tag/v2.0.0 .
This is the source location for the tested 2.0.0 images when they are published; it does not assert that the binary images are already available.

## Release files / Файлы релиза

| File | Contents / Содержимое |
| --- | --- |
| project-source-2.0.0.tar.gz | Project source and build definitions / Код проекта и сборочные файлы |
| source-materials-2.0.0-draft.tar.gz | Exact dependency inventory, sources, recipes and notices / Перечень зависимостей, исходники, рецепты и уведомления |
| debian-verification-2.0.0.tar.gz | Exact Debian source files, checksums and retained DSC files / Перечень и проверка исходников Debian |
| release-provenance-supplement-2.0.0.tar.gz | Base build definitions and http-serde notice / Сборочные материалы и уведомление http-serde |
| debian-legacy-source-2.0.0.tar.gz | Direct source downloads for 52 selected Debian versions, including patches / Исходники и патчи выбранных версий Debian |
| alpine-legacy-source-2.0.0.tar.gz | Direct source downloads and pinned recipes for six Alpine versions / Исходники и рецепты выбранных версий Alpine |
| notice-supplement-2.0.0.tar.gz | Additional third-party notices and MPL-2.0 terms / Дополнительные лицензионные уведомления |

The selected source archives supplement the full source index; they are not a mirror of every dependency. Run the following in a directory containing all listed checksum files and their referenced attachments:

```sh
sha256sum -c SHA256SUMS
sha256sum -c PROVENANCE-SHA256SUMS
sha256sum -c SOURCE-DELIVERY-SHA256SUMS
```

The two historical Markdown review attachments are intentionally retained unmodified so that their original checksums remain valid.

## Obtain other exact dependency sources / Получение остальных исходников

Unpack the archives into an empty working directory without root privileges.

- Debian: use `debian-verification/report.json` and the retained DSC files in `debian-verification/dsc/`. The report records exact filenames, URLs, sizes and SHA-256 digests. Download all files for the required source package/version, keeping the recorded filenames.
- Alpine, Nginx and Rust: unpack `materials/source-materials-rc.3.4-review.tar.gz` from the main source-material archive and use its `source-materials/source-index.tsv` or JSON. Consult `materials/base-layer-review/alpine-inputs.json` for older base package versions. Pinned recipes and retained archives are included. Prefer the retained files where available. For libyuv use the recorded content-checksum method if the compressed archive changes.
- The provenance supplement records the exact base image platform identities, build definitions and additional license material.

The nested RC archive is historical third-party review evidence, not the identity of the Stable images or previously published RC images. The Stable manifest identifies the exact tested source and local image configuration IDs; registry manifest digests are recorded separately after promotion.

Example: list the source files for fdroidserver:

```sh
jq -r '.packages[] | select(.package == "fdroidserver") |
  .files[] | [.name, .url, .sha256, .bytes, .status] | @tsv' \
  debian-verification/report.json
```

## Availability / Доступность

The distribution is hosted on GitHub, with exact official third-party source locations used where the applicable license permits. Source access must remain free and equivalent to binary access. GPLv3 section 6(d) permits equivalent access via another server; GPLv2 section 3 and LGPL variants have their own requirements. The direct-source supplements address selected legacy-license components; their selection is not an exhaustive legal certification.

If an exact source or required notice is unavailable, report the version, component, URL and expected digest at https://github.com/NyxorLabs/F-Droid-Updater/issues . The maintainer must restore required access or suspend affected binary distribution. A request channel is not a substitute for required public source access. No private NAS access, credentials or signing keys are required.

The project does not relicense mirrored APKs. Operators must separately meet their obligations for applications they redistribute.

License references: https://www.gnu.org/licenses/gpl-3.0.html#section6 and https://www.gnu.org/licenses/old-licenses/gpl-2.0.html#section3 .
