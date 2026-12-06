<div align="center">
  <img src="web/favicon.svg" alt="F-Droid Updater" width="100">
  <h1>F-Droid Updater</h1>
  <h3>Your repository. Your apps. Automatic updates.</h3>
  <a href="https://github.com/NyxorLabs/F-Droid-Updater/releases"><img alt="Stable release" src="https://img.shields.io/github/v/release/NyxorLabs/F-Droid-Updater"></a>
  <a href="https://github.com/NyxorLabs/F-Droid-Updater/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/NyxorLabs/F-Droid-Updater/actions/workflows/ci.yml/badge.svg"></a>
  <a href="https://github.com/NyxorLabs/F-Droid-Updater/pkgs/container/f-droid-updater"><img alt="Docker GHCR" src="https://img.shields.io/badge/Docker-GHCR-2496ed?logo=docker&logoColor=white"></a>
  <a href="LICENSE"><img alt="GPL-3.0-only" src="https://img.shields.io/badge/license-GPL--3.0--only-blue"></a>
  <p><a href="README.md">Русский</a> · <b>English</b></p>
  <p><a href="#features">Features</a> · <a href="#installation">Installation</a> · <a href="#first-start">First start</a> · <a href="#environment-variables">Environment</a> · <a href="#documentation">Documentation</a></p>
</div>

## What is F-Droid Updater?

**F-Droid Updater** is a self-hosted application for a home server or NAS that automatically gathers Android APKs from GitHub releases into your own F-Droid repository. Manage sources in a browser and install or update apps using the F-Droid client.

It is not an app store or build server: original APKs are neither modified nor re-signed. Repository indexes are signed with your own key, stored on your server.

## Features

| | |
| --- | --- |
| 🔎 **Sources** | Discover APKs from GitHub repositories, select assets and inspect them before saving. |
| 🔄 **Automatic updates** | Stable releases, all releases, prereleases only or a fixed release tag. |
| 📦 **APK variants** | Select architectures and variants independently, retain multiple versions, pause or remove variants. |
| 🛡️ **APK verification** | Developer certificate pinning, SHA-256, package and version verification, optional or required detached GPG verification. |
| 📱 **Public catalog** | Apps, versions, architectures, local APK-derived icons and a connection QR code. |
| 🌐 **Administration** | Russian and English web UI, update status and source settings. |
| 🗄️ **Storage** | One container, persistent data and optional separate APK storage. |
| 🔐 **Admin access** | HTTP Basic authentication, CSRF checks, login failure budgets and optional private admin port. |

## Installation

The following guide is for the **2.1** single-container architecture: Linux/amd64, Docker Compose v2 or TrueNAS SCALE. Use a versioned registry image only after its release appears on the [Releases page](https://github.com/NyxorLabs/F-Droid-Updater/releases). For version 2.0.0 see the [legacy installation guide](https://github.com/NyxorLabs/F-Droid-Updater/blob/v2.0.0/docs/INSTALL.md).

### Docker Compose

Create a dedicated directory for a new installation:

```bash
mkdir fdroid-updater
cd fdroid-updater
curl -fL https://raw.githubusercontent.com/NyxorLabs/F-Droid-Updater/v2.1.0/compose.yaml -o compose.yaml
```

Set a unique `FDROID_ADMIN_PASSWORD` in the Compose file. Configure HTTPS using a trusted reverse proxy; the default bind is loopback-only.

```bash
docker compose config --quiet
docker compose pull
docker compose up -d
docker compose ps
```

Open **http://localhost:18091/admin/** on the server. The public catalog is at **http://localhost:18091/**. Data is stored in a persistent Docker volume.

[Main Compose](compose.yaml) · [Optional isolated admin example](deploy/examples/isolated-admin.yaml).

### TrueNAS SCALE

Use **Apps → Discover Apps → Custom App** and create `fdroid-updater` using the standard form, not Install via YAML. Create a dedicated POSIX dataset and grant the chosen UID/GID write access first.

| Setting | Value |
| --- | --- |
| Image Repository | `ghcr.io/nyxorlabs/f-droid-updater` |
| Tag | `2.1.0` (after publication) |
| Custom User | UID 568, GID 568 or another non-root identity |
| Public port | 18091 → 8080/TCP |
| Host Path | `/mnt/POOL/F-Droid-Updater/data` → `/data` |
| Environment | `FDROID_ADMIN_PASSWORD` — unique password |

Optionally mount a separate dataset at `/data/repository`. For isolated administration, set `FDROID_ADMIN_PORT=8081` and map 18092 → 8081/TCP only on a trusted network. Do not expose the admin port to the Internet. Root, privileged mode and Docker socket access are not required.

Open `http://TRUENAS-IP:18091/admin/` (or port 18092 in isolated mode). TrueNAS Community Apps integration is planned, not currently available from the official catalog.

### Upgrades

Stop the application and back up all persistent storage consistently. Preserve UID/GID, paths, signing identity and settings. Replace the image tag with a published version, restart and verify the repository in F-Droid. Never delete volumes to upgrade. Migration from the legacy two-container deployment to 2.1 managed mode is not an accepted upgrade path.

## First start

1. Sign in to the administration interface using the configured password.
2. Set the public HTTPS address, name, description and update interval.
3. Add a GitHub repository URL, select the update channel and choose APKs.
4. Inspect the APKs and independently confirm developer certificate fingerprints. Save the sources and start an update.
5. Open the public catalog, verify the repository signing fingerprint and connect F-Droid using the link or QR code.

The typical repository URL is `https://fdroid.example.org/fdroid/repo`. The signing identity is preserved after initialization. Confirm a public URL change in the admin UI to republish the index and QR code with the existing key and APKs, without downloading them again. The previous signed snapshot remains published until the new one is ready. Configure HTTPS and update clients or keep the old domain reachable.

## Environment variables

Set these in Docker Compose `environment:` or the TrueNAS Custom App environment section.

| Variable | Default | Description |
| --- | --- | --- |
| `FDROID_ADMIN_USER` | `admin` | Administrator username. |
| `FDROID_ADMIN_PASSWORD` | required | Unique password, 6–128 printable characters including ASCII uppercase, lowercase, a digit and one of `!@#$%^&*-_`. Prefer a long random password. |
| `FDROID_ADMIN_PORT` | empty | Shared admin on 8080, or separate TCP port 1024–65535 excluding 8080. |
| `GITHUB_TOKEN` | empty | Optional GitHub API token to increase API limits. |
| `FDROID_DATA_DIR` | `/data` | Persistent data path; leave unchanged for standard deployments. |
| `FDROID_REPOSITORY_DIR` | `/data/repository` | Repository storage, optionally a separate persistent mount. |

Repository name, description, URL, update interval (300–604800 seconds, default 21600) and sources are configured in the web UI. Upload or reset the repository icon in the admin UI (PNG up to 2 MiB, 16–1024 pixels per side, scaled to at most 512 pixels). The signed index is regenerated with the existing key without downloading APKs again. Keep passwords and tokens private.

## Security

Use HTTPS and restrict administration to a trusted network or VPN. Run as non-root. Docker deployments should use a read-only root filesystem, writable /tmp, dropped capabilities and no-new-privileges. Preserve the signing key during upgrades. F-Droid verifies signed repository indexes; the browser catalog does not.

First-use certificate verification requires an independently trusted source. CI blocks HIGH/CRITICAL dependency findings with available fixes; unfixed vulnerabilities remain a risk. Tool environment isolation is not full filesystem or network isolation of every APK parser. See the [security review](docs/SECURITY-REVIEW.md).

## Documentation

| Guide | Contents |
| --- | --- |
| [Installation and setup](docs/INSTALL.md) | Docker, TrueNAS, environment and first start |
| [Backup and upgrades](docs/INSTALL.md#5-backup-upgrade-and-recovery) | Signing identity, storage and recovery |
| [Security](docs/SECURITY-REVIEW.md) | Trust model and limitations |
| [Changelog](CHANGELOG.md) | Version history |
| [Release procedure](docs/RELEASE.md) | Tested-image publication |
| [Roadmap](docs/ROADMAP.md) | Future development |

## Authors and license

F-Droid Updater is developed by **NyxorLabs**. Project code is [GPL-3.0-only](LICENSE). Third-party components retain their licenses, including fdroidserver (AGPL-3.0-or-later). Version-specific source materials are linked from each [application release](https://github.com/NyxorLabs/F-Droid-Updater/releases). Starting with 2.1.0 Stable they are hosted in technical prereleases `sources-v<version>` in the same repository; earlier published releases retain their original assets. See [third-party notices](THIRD_PARTY_NOTICES.md) and [distribution requirements](docs/LICENSING.md).

This independent project is not affiliated with the official F-Droid service. Distribute only APKs for which you have the necessary rights.
