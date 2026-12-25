<p align="center">
  <img src="docs/assets/hsync-desktop-social-preview.png" alt="HSYNC Desktop — Real-time file sync, no command line. Guided setup, a preview before changes, and per-file progress. No cloud account. Windows, macOS, Linux, Raspberry Pi (64-bit). Screenshot of the main window.">
</p>

<p align="center">
  <a href="https://github.com/albertsdk/hsync-desktop/releases/latest">Download HSYNC Desktop</a> ·
  <a href="docs/first-sync.md">First sync</a> ·
  <a href="docs/README.md">Documentation</a> ·
  <a href="https://github.com/albertsdk/hsync">HSYNC ecosystem</a>
</p>

<p align="center">
  <a href="https://github.com/albertsdk/hsync-desktop/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/albertsdk/hsync-desktop/ci.yml?branch=main&amp;label=CI&amp;logo=github" alt="CI build status"></a>
  <a href="https://codecov.io/gh/albertsdk/hsync-desktop"><img src="https://codecov.io/gh/albertsdk/hsync-desktop/graph/badge.svg?branch=main" alt="Test coverage"></a>
  <a href="https://github.com/albertsdk/hsync-desktop/releases/latest"><img src="https://img.shields.io/github/v/release/albertsdk/hsync-desktop?sort=semver&amp;label=release" alt="Latest release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/albertsdk/hsync-desktop?label=license" alt="License: BSD-3-Clause"></a>
  <a href="https://www.qt.io/"><img src="https://img.shields.io/badge/stack-Qt_6-41CD52?logo=qt&amp;logoColor=white" alt="Technology stack: Qt 6"></a>
</p>

> [!TIP]
> **Try HSYNC with a test folder first.** Synchronization can propagate deletions.
> Keep an independent, verified backup of anything important.

## What makes HSYNC Desktop different

| | Feature | What it means for you |
| --- | --- | --- |
| 🧭 | **Guided setup** | Pick a folder and connect in a few steps: peer-to-peer on the same network, an HSYNC Server, or an existing connection. |
| 🔍 | **Review before applying** | The sync preview shows what will be uploaded, downloaded, deleted, or renamed before any change is made. |
| 🎬 | **Large files start early** | Optionally, recordings and long exports are copied while they are still being written, and appear on other devices only when complete. Enable it on every device that should send or receive early. See [Early transfer](docs/settings-advanced.md#early-transfer). |
| 📊 | **See what is happening** | Per-file progress, a live log, connection state, and desktop notifications keep long transfers understandable. |
| 🛡️ | **Deletions under control** | A cycle that would delete too many files skips those deletions and warns you, and files removed by a sync can be restored from the trash browser. |
| ⚖️ | **No silent overwrites** | When two devices edit the same file, the other version is kept next to it as a conflict copy. |
| 🔗 | **Share once, temporarily** | A disposable LAN share with a one-off invite, a generated password, and a locked session UI. See [Share a folder temporarily](docs/temporary-sharing.md). |
| 🌍 | **At home on your desktop** | System tray, multiple shares, 11 languages, and light and dark themes. |

## Install

Pick the package for your platform. Every package **bundles the matching `hsync`
engine**: you do not need to install the CLI, Python, or any runtime separately.

| Platform | Recommended package |
| --- | --- |
| Windows 10/11 (x64) | [Windows installer](docs/getting-started-windows.md) (`.exe`) |
| macOS (Apple silicon or Intel) | [macOS disk image](docs/getting-started-macos.md) (`.dmg`) |
| Debian / Ubuntu (amd64, arm64) | [Debian package](docs/getting-started-deb.md) (`.deb`) |
| Fedora / RHEL / Rocky / Alma (x86_64; aarch64 on EL10+) | [RPM package](docs/getting-started-rpm.md) (`.rpm`) |
| Other Linux | [AppImage](docs/getting-started-appimage.md) (x86_64) or [installer script](docs/getting-started-script.md) (x86_64, aarch64) |
| Linux with `snapd` | [Snap package](docs/getting-started-snap.md) — store review pending; the release `.snap` is available |
| Portable / advanced | [Standalone binary](docs/getting-started-binary.md) (`.tar.gz`) |

The [Getting Started chooser](docs/getting-started.md) compares the methods and
links to the complete, copy-paste instructions for each one.

## Connect your devices

- **Same network (p2p).** Devices find each other automatically; choose a shared
  password to authorize changes. No server is required.
- **Through your own server.** Use an HSYNC Server connection when you want a
  central copy or devices that are not online together.

HSYNC Desktop is the client-side application: it can connect to an HSYNC Server,
but it does not host the server itself. Start with
[Choose how your devices connect](docs/choose-connection.md) and then follow
[Your first sync](docs/first-sync.md).

## What you can do

- Sync a folder between computers in both directions, in real time.
- Run one-way uploads, one-way downloads, and read-only mirrors.
- Exclude files with `.hsyncignore` rules and a built-in editor.
- Download a file from any device that already has it, not only from the primary.
- Limit bandwidth when a transfer should not saturate the link.
- Manage several shares, each with its own connection.

Settings and connection details are covered in
[Configuration](docs/configuration.md); day-to-day use is in
[Sync basics](docs/sync-basics.md).

## Privacy and security

- **Self-hosted by design.** There is no vendor account and no telemetry. In
  Server Mode your data goes only to the server you run.
- **Encrypted transports.** HTTPS/WSS on the network, with peer identity pinned
  by certificate fingerprint in p2p mode.
- **Local secrets.** Credentials and keys stay on your machine and are managed
  through the app's connection dialogs.

See [Secrets and credentials](docs/secrets.md) for the details.

## Requirements

- **To run:** one of the packages above. No Python installation is required.
- **To build from source:** Python 3.12+, Poetry, and the platform build
  dependencies. See [Contributing](CONTRIBUTING.md).

## Documentation

| Guide | What it covers |
| --- | --- |
| [Documentation index](docs/README.md) | The complete map of the Desktop guides |
| [Getting started](docs/getting-started.md) | Choose a package and install it |
| [First sync](docs/first-sync.md) | Connect two devices and verify a transfer |
| [Connection settings](docs/settings-connection.md) | p2p, Server Mode, and connection management |
| [Configuration](docs/configuration.md) | Settings, sync rules, and advanced options |
| [Sync basics](docs/sync-basics.md) | Start, stop, preview, and read the file list |
| [Troubleshooting](docs/troubleshooting.md) | Common errors and how to resolve them |
| [FAQ](docs/faq.md) | Short answers and platform notes |

## Part of the HSYNC ecosystem

| Project | Role |
| --- | --- |
| [HSYNC Main](https://github.com/albertsdk/hsync) | Umbrella overview and project chooser |
| [HSYNC Client](https://github.com/albertsdk/hsync-client) | `hsync` CLI and sync engine |
| [HSYNC Server](https://github.com/albertsdk/hsync-server) | Optional central hub |
| [HSYNC Rendezvous](https://github.com/albertsdk/hsync-rendezvous) | Optional cross-network peer discovery and relay |
| [HSYNC Common](https://github.com/albertsdk/hsync-common) | Shared library and protocol |
| [HSYNC WD My Cloud OS5](https://github.com/albertsdk/hsync-wd-os5) | NAS package and web UI |
| HSYNC Android | Android app *(in development; repository not yet public)* |

## Contributing and security

Contributions are welcome: read [CONTRIBUTING.md](CONTRIBUTING.md) and the
[Code of Conduct](CODE_OF_CONDUCT.md). The people behind the project are listed in
[CONTRIBUTORS.md](CONTRIBUTORS.md). See the [Changelog](CHANGELOG.md) and
[open issues](https://github.com/albertsdk/hsync-desktop/issues).

To report a vulnerability, use GitHub's private advisory page:
**[Report a vulnerability](https://github.com/albertsdk/hsync-desktop/security/advisories/new)**.
See [SECURITY.md](SECURITY.md) for supported versions and hardening advice.

## A note from the maintainer

HSYNC started from a personal need: replicating a folder from a PC or an Android
device to a NAS, mainly for backup. None of the tools I tried met all my
requirements, so I built one, and used it to learn the languages, algorithms,
and frameworks involved along the way. What began as a hobby has grown into a
complete ecosystem under continuous development.

HSYNC is developed in spare time. Please keep that in mind when you open an
issue or a pull request: we are all doing our best to build something useful
together.

## License & disclaimer

Distributed under the [BSD 3-Clause License](LICENSE).

> [!WARNING]
> HSYNC can create, overwrite, move, and delete files. Misconfiguration, software
> defects, or unexpected conditions may result in data loss or corruption. Test
> with non-critical data first and always maintain verified, independent backups.

This disclaimer supplements, and does not replace, the warranty disclaimer and
limitation of liability of the [BSD 3-Clause License](LICENSE): the software is
provided "as is", without warranty of any kind.
