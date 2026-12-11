<p align="center">
  <img src="docs/assets/hsync-logo-horizontal.svg" alt="HSYNC logo" width="320">
</p>

<h1 align="center">HSYNC Desktop</h1>

<p align="center">
  The graphical app for <strong>real-time file synchronization</strong> on Windows, macOS, and Linux.<br>
  Guided setup, a preview before changes, and per-file progress — without the command line.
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
  <a href="https://github.com/albertsdk/hsync-desktop/releases/latest"><img src="https://img.shields.io/badge/packages-deb_|_rpm_|_snap_|_AppImage_|_.exe_|_.dmg-informational" alt="Package formats: deb, rpm, snap, AppImage, Windows installer, disk image"></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/albertsdk/hsync-desktop?label=license" alt="License: BSD-3-Clause"></a>
  <a href="https://www.qt.io/"><img src="https://img.shields.io/badge/stack-Qt_6-41CD52?logo=qt&amp;logoColor=white" alt="Technology stack: Qt 6"></a>
</p>

<p align="center">
  <img src="docs/assets/hsync-desktop-gui.png" alt="HSYNC Desktop main window: file transfer panel with per-file progress, status bar and live log" width="760">
</p>

> [!TIP]
> **Try HSYNC with a test folder first.** Synchronization can propagate deletions.
> Keep an independent, verified backup of anything important.

## Why HSYNC Desktop

- **Guided setup.** Choose a local folder and connect in a few steps: peer-to-peer
  on the same network, an HSYNC Server, or an existing connection.
- **Review before applying.** The sync preview shows what will be uploaded,
  downloaded, deleted, or renamed before any change is made.
- **See what is happening.** Per-file progress, a live log, connection state, and
  desktop notifications keep long transfers understandable.
- **Keep it running.** System tray integration, multiple shares, conflict
  handling, a trash browser, 11 languages, and light/dark themes.
- **Share once, temporarily.** Create a disposable LAN share with a one-off
  invite, a generated password and a locked session UI; ending it removes the
  session locally. See [Share a folder temporarily](docs/temporary-sharing.md).

## Install

Pick the package for your platform. Every package **bundles the matching `hsync`
engine**: you do not need to install the CLI, Python, or any runtime separately.

| Platform | Recommended package |
| --- | --- |
| Windows 10/11 (x64) | [Windows installer](docs/getting-started-windows.md) (`.exe`) |
| macOS (Apple silicon or Intel) | [macOS disk image](docs/getting-started-macos.md) (`.dmg`) |
| Debian / Ubuntu (amd64, arm64) | [Debian package](docs/getting-started-deb.md) (`.deb`) |
| Fedora / RHEL / Rocky / Alma (x86_64; aarch64 on EL10+) | [RPM package](docs/getting-started-rpm.md) (`.rpm`) |
| Other Linux (x86_64) | [AppImage](docs/getting-started-appimage.md) or [installer script](docs/getting-started-script.md) |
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
- Choose how conflicts are resolved: keep local, keep remote, or keep both.
- Exclude files with `.hsyncignore` rules and a built-in editor.
- Limit bandwidth when a transfer should not saturate the link.
- Restore files this device deleted from the trash browser.
- Manage several shares, each with its own connection.
- Use simulation mode to preview changes without applying them.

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
| [HSYNC Android](https://github.com/albertsdk/hsync-android) | Android app *(in development)* |

## Contributing and security

Contributions are welcome: read [CONTRIBUTING.md](CONTRIBUTING.md) and the
[Code of Conduct](CODE_OF_CONDUCT.md). The people behind the project are listed in
[CONTRIBUTORS.md](CONTRIBUTORS.md). See the [Changelog](CHANGELOG.md) and
[open issues](https://github.com/albertsdk/hsync-desktop/issues).

To report a vulnerability, use GitHub's private advisory page:
**[Report a vulnerability](https://github.com/albertsdk/hsync-desktop/security/advisories/new)**.
See [SECURITY.md](SECURITY.md) for supported versions and hardening advice.

## 🙋‍♂️ A note from the maintainer

This project was born out of the need for a system capable of replicating the
contents of a folder from a PC or Android device to a NAS, primarily for backup
purposes. Several solutions were already available, but I couldn't find one that
met all my requirements. This led to the somewhat questionable decision to
develop one from scratch, while also providing an opportunity to gain a deeper
understanding of programming languages, algorithms, frameworks, and related
technologies.

Originally conceived as a hobby project, HSYNC has been under continuous
development ever since. I believe it has now evolved to the point where its
capabilities are comparable to those of commercial solutions, while also offering
some distinctive features. As a result, it may also be suitable for deployment in
certain production environments.

HSYNC is a passion project that I primarily develop and maintain in my spare
time. Please keep this in mind when interacting with the project: we're all doing
our best to build something great together, but this is not a paid, full-time job
for any of us.

## Disclaimer

> [!WARNING]
> **HSYNC manipulates files and directories** — it creates, overwrites, moves, and deletes data.
> Misconfiguration, software defects, or other unforeseen conditions may lead to **data loss or
> corruption**. **Use at your own risk and always keep verified, independent backups.**

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE, AND NONINFRINGEMENT. Although the author has implemented reasonable safety measures, IN NO EVENT SHALL THE AUTHOR OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES, OR OTHER LIABILITY — including, without limitation, any direct, indirect, incidental, special, exemplary, or consequential damages, loss of data, or business interruption — WHETHER IN AN ACTION OF CONTRACT, TORT, OR OTHERWISE, ARISING FROM, OUT OF, OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.

This disclaimer supplements, and does not replace, the warranty disclaimer and limitation of liability provisions of the [BSD 3-Clause License](LICENSE), which govern this software.

## License

Distributed under the [BSD 3-Clause License](LICENSE).
