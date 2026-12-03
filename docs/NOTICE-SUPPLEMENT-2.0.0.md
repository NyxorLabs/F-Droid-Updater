# Additional third-party notices and scope — 2.0.0

This supplement concerns the tested revision 71d28f7459d967338d031c47e01bea6c703181a1 and must be read with the existing source materials and provenance supplement. It does not declare all licensing obligations satisfied.

## Alpine ca-certificates 20261020-r0

The retained exact APKBUILD (e78f5987166c6ffbe23f6472e2e8f040298fe2da), Makefile and source identify the installed package and bundle as MPL-2.0 AND MIT. The Makefile installs the compiled c_rehash and update-ca-certificates programs, and generates certificates from Mozilla NSS data. The source archive containing the original certdata.txt and its MPL notice is already retained in source-materials-2.0.0-draft.tar.gz, nested source-materials-rc.3.4-review.tar.gz, sources/ca-certificates-20261020.tar.bz2. The package recipe declares a GPL script not shipped in the binary package.

### c_rehash.c — original attribution and MIT terms

Copyright (c) 2013-2014 Timo Teräs <timo.teras@iki.fi>
All rights reserved.

The source header identifies the MIT license and points to http://opensource.org/licenses/MIT. The corresponding standard MIT permission and warranty text follows. This attribution is taken from the exact retained source, not invented for update-ca.c or other files.

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

### Mozilla certificate data

Original notice: This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not distributed with this file, You can obtain one at http://mozilla.org/MPL/2.0/.

Full terms: https://www.mozilla.org/MPL/2.0/ . The exact source archive is already included in the release materials; the standalone MPL-2.0 text is copied from the retained Debian common-licenses archive into the notice supplement.

## FreeType 2.14.3-r0

Both final and base inventories list freetype but not freetype-demos. The exact APKBUILD ad16b0afc1a315c4095a75ff72ebbe3cfa29b671 builds via the ft2demos Meson project and moves usr/bin into the separate demos subpackage. The retained Meson file imports freetype2 as a subproject and defines separate demo executables and support libraries. The mac/getargv.c notice pertains to demo code; no evidence of that code being linked into the shipped FreeType library was found in the reviewed build definition. Preserve the ft2demos archive as a build input and retain FreeType's existing FTL/GPL notices. Do not equate absence in package inventories with an exhaustive inspection of all historical layer bytes.

## tzdata 2026f-r0 and posixtz 0.5

The exact APKBUILD 63faba7f731ad47f4cd60d3ff34ff1aadd49c091 builds the posixtz CLI, then moves usr/bin and usr/sbin into tzdata-utils. Neither tzdata-utils nor lua-posixtz occurs in the base or final package inventory. The Lua module is not built by that recipe. The installed tzdata package contains timezone data; the retained posixtz source includes LGPL-2-or-later C code and separate Lua code. Retain the source archive, recipe and patches as build-input evidence. Do not declare the entire source archive public domain.

## http-serde 2.1.1

The existing release-provenance-supplement-2.0.0.tar.gz contains the Debian same-version copyright record (Kornel, 2020–2024, Apache-2.0 or MIT) and matching crate hash and revision, with applicable license terms. The original upstream standalone license was not obtained; the downstream record must remain identified as such.
