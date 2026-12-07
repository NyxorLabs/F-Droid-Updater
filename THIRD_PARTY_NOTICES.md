# Third-party notices

Copyright (c) 2026 F-Droid Updater contributors. The project's own code is GPL-3.0-only; this is not a blanket license for every component of the container image or for mirrored APKs.

## Principal dependencies (2.1, single-container architecture)

For the previously distributed two-image 2.0.0 release, see its version-specific notices and materials. Nginx and Alpine are no longer part of the current application image.

| Component | Upstream license (principal code) | Use / source |
| --- | --- | --- |
| fdroidserver | AGPL-3.0-or-later | Index generation and Python icon compatibility adapter; verification uses independent project code and OpenJDK; https://gitlab.com/fdroid/fdroidserver ; https://packages.debian.org/trixie/fdroidserver ; alpha.4 specializes the Java dependency only, retaining the original payload, notices and exact Debian source version. |
| Androguard | Apache-2.0 (see installed notice) | APK resource resolution; https://github.com/androguard/androguard ; from 2.2.0-alpha.3 the original Debian payload is retained with a specialized parser-only dependency profile. Exact Debian source version, repack script and copyright notices are retained. The standalone reverse-engineering CLI is outside the supported runtime scope. |
| CPython | PSF-2.0 and historical notices | Interpreter; https://docs.python.org/3/license.html |
| PyYAML | MIT | Imported Python library; https://github.com/yaml/pyyaml |
| Pillow | MIT-CMU (historically described as HPND) | Imported Python library; https://github.com/python-pillow/Pillow |
| python-qrcode | BSD-3-Clause, upstream notices | Imported Python library; https://github.com/lincolnloop/python-qrcode |
| Android apksig/apksigner and aapt | principally Apache-2.0; component-specific notices apply | External tools; https://source.android.com/docs/setup/about/faqs ; https://packages.debian.org/trixie/apksigner . Starting with 2.2.0-alpha.2, APKSigner is locally repackaged with a headless Java dependency only (Debian bug #1152845). The original executable payload and Debian notices are preserved; the exact upstream Debian source version and repackaging script are included in versioned source materials. |
| OpenJDK | principally GPL-2.0 with Classpath exception, component-specific notices apply | External Java tools; https://openjdk.org/ . From alpha.4 the original Debian JRE and original matching jar and jarsigner launchers are distributed (jar added in alpha.4.1); the launchers are tracked in fdroid-updater-jarsigner with exact OpenJDK source identity and copied Debian copyright. The separate compiler stage is not shipped. |
| GnuPG | principally GPL-3.0-or-later; component-specific notices apply | External signature verification tool; https://gnupg.org/ |
| Waitress | ZPL-2.1; bundled wasyncore under Python-Rushing | WSGI server; https://github.com/Pylons/waitress ; https://packages.debian.org/trixie/python3-waitress ; full Debian copyright and license in `/usr/share/doc/python3-waitress/copyright` |
| libnss-wrapper | See installed Debian copyright | Private NSS identity for arbitrary non-root UID/GID; https://packages.debian.org/trixie/libnss-wrapper ; full notice in `/usr/share/doc/libnss-wrapper/copyright` |
| Cairo | LGPL-2.1-or-later / MPL-1.1 | Native icon rendering; https://cairographics.org/ |
| FontTools | MIT | Vector path parsing; https://github.com/fonttools/fonttools |
| Munkres | See installed Debian copyright | Supported lightweight FontTools dependency alternative; https://packages.debian.org/trixie/python3-munkres ; full notice in `/usr/share/doc/python3-munkres/copyright` |
| libseccomp | LGPL-2.1-only (see installed notice) | Linux syscall filter; https://github.com/seccomp/libseccomp |
| Debian packages and base-image layers | Multiple licenses | https://www.debian.org/ |

These are principal upstream licensing families, not a complete package-level bill of materials. Exact versions, Debian patches, bundled code and applicable notices must be checked against the actual image. Preserve package copyright files and notices. GPL and AGPL texts are included in LICENSE and LICENSES/AGPL-3.0-only.txt. All original third-party copyright and license terms remain in effect. The OCI license label describes project-owned code, not every installed package.

No third-party APK is relicensed by this project. A repository operator is responsible for permission to redistribute each mirrored application and for meeting its notices and corresponding-source obligations, if any. An original signature alone does not establish redistribution permission.

The name F-Droid identifies interoperability with F-Droid tools and clients; this is an independent project, not an official F-Droid service.

The icon renderer uses the default AOSP adaptive icon mask geometry from Android 16 config_icon_mask (Android Open Source Project, Apache-2.0); https://github.com/aosp-mirror/platform_frameworks_base/blob/android-16.0.0_r1/core/res/res/values/config.xml. It does not reproduce device-specific launcher masks.
