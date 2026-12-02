# Third-party notices

Copyright (c) 2026 F-Droid Updater contributors. The project's own code is GPL-3.0-only; this is not a blanket license for every component of either container image or for mirrored APKs.

## Principal dependencies

| Component | Upstream license (principal code) | Use / source |
| --- | --- | --- |
| fdroidserver | AGPL-3.0-or-later | Imported Python modules and CLI; https://gitlab.com/fdroid/fdroidserver ; https://packages.debian.org/trixie/fdroidserver |
| CPython | PSF-2.0 and historical notices | Interpreter; https://docs.python.org/3/license.html |
| PyYAML | MIT | Imported Python library; https://github.com/yaml/pyyaml |
| Pillow | MIT-CMU (historically described as HPND) | Imported Python library; https://github.com/python-pillow/Pillow |
| python-qrcode | BSD-3-Clause, upstream notices | Imported Python library; https://github.com/lincolnloop/python-qrcode |
| Android apksig/apksigner and aapt | principally Apache-2.0; component-specific notices apply | External tools; https://source.android.com/docs/setup/about/faqs ; https://packages.debian.org/trixie/apksigner |
| OpenJDK | principally GPL-2.0 with Classpath exception, component-specific notices apply | External Java tools; https://openjdk.org/ |
| GnuPG | principally GPL-3.0-or-later; component-specific notices apply | External signature verification tool; https://gnupg.org/ |
| Nginx | BSD-2-Clause | Separate web server; https://nginx.org/ |
| Debian and Alpine packages, base-image layers | Multiple licenses | https://www.debian.org/ ; https://alpinelinux.org/ |

These are principal upstream licensing families, not a complete package-level bill of materials. Exact versions, Debian patches, bundled code and applicable notices must be checked against the actual image. Preserve package copyright files and notices. GPL and AGPL texts are included in LICENSE and LICENSES/AGPL-3.0-only.txt. All original third-party copyright and license terms remain in effect. The OCI license label describes project-owned code, not every installed package.

No third-party APK is relicensed by this project. A repository operator is responsible for permission to redistribute each mirrored application and for meeting its notices and corresponding-source obligations, if any. An original signature alone does not establish redistribution permission.

The name F-Droid identifies interoperability with F-Droid tools and clients; this is an independent project, not an official F-Droid service.
