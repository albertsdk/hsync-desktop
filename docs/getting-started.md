# HSYNC Desktop — Getting Started

HSYNC Desktop is the graphical application for Windows, macOS and Linux: a
tray-resident interface to start and stop sync, watch transfers and adjust
settings, with the `hsync` client engine bundled. The server and search server
are separate projects:
[HSYNC Server](https://github.com/albertsdk/hsync-server) and
[HSYNC Rendezvous](https://github.com/albertsdk/hsync-rendezvous).

Pick **one** installation method below, from the simplest to the most involved.

| # | Method | Platform | Best for | Guide |
| - | ------ | -------- | -------- | ----- |
| 1 | **Installer script** (`install.sh` via `curl`) | <img src="assets/os/linux.svg" alt="Linux" width="16" height="16"> <img src="assets/os/apple.svg" alt="macOS" width="16" height="16"> | Least setup: one command, installs under your home, no `sudo` | [Install with the script](getting-started-script.md) |
| 2 | **Standalone binary** | <img src="assets/os/linux.svg" alt="Linux" width="16" height="16"> <img src="assets/os/apple.svg" alt="macOS" width="16" height="16"> <img src="assets/os/windows.svg" alt="Windows" width="16" height="16"> | You prefer to download and extract the archive yourself | [Standalone binary](getting-started-binary.md) |
| 3 | **Debian/Ubuntu package** (`.deb`) | <img src="assets/os/debian.svg" alt="Debian" width="16" height="16"> <img src="assets/os/ubuntu.svg" alt="Ubuntu" width="16" height="16"> | A Debian/Ubuntu host with a desktop-menu entry and a system package | [Debian package](getting-started-deb.md) |
| 4 | **RPM package** (`.rpm`) | <img src="assets/os/redhat.svg" alt="Red Hat" width="16" height="16"> <img src="assets/os/fedora.svg" alt="Fedora" width="16" height="16"> | A RHEL/Rocky/Alma/Fedora host with a desktop-menu entry and a system package | [RPM package](getting-started-rpm.md) |
| 5 | **AppImage** (portable, Linux x86_64) | <img src="assets/os/linux.svg" alt="Linux" width="16" height="16"> | A Linux desktop where you want one self-contained file and no installation | [AppImage](getting-started-appimage.md) |
| 6 | **Snap package** | <img src="assets/os/ubuntu.svg" alt="Ubuntu" width="16" height="16"> | A Linux desktop with `snapd`: classic confinement; store review pending, with the release `.snap` available now | [Snap package](getting-started-snap.md) |
| 7 | **macOS `.dmg`** (Apple silicon or Intel) | <img src="assets/os/apple.svg" alt="macOS" width="16" height="16"> | A Mac where you want the standard drag-to-Applications app | [macOS](getting-started-macos.md) |
| 8 | **Windows installer** (`.exe`) | <img src="assets/os/windows.svg" alt="Windows" width="16" height="16"> | A Windows x64 host: per-user install, Start Menu shortcut | [Windows installer](getting-started-windows.md) |
| 9 | **From source** (clone and run) |  | Development, or a host where you control the toolchain | [Run from source](getting-started-source.md) |

## Requirements

- <img src="assets/os/linux.svg" alt="Linux" width="16" height="16"> Linux **x86_64** or **aarch64**, <img src="assets/os/apple.svg" alt="macOS" width="16" height="16"> macOS 14 or later (Intel or Apple silicon), or <img src="assets/os/windows.svg" alt="Windows" width="16" height="16"> Windows
  **10 (version 1809 or later) or 11, x64**
- The `hsync` engine is bundled by every method: no separate `hsync-client`
  install is needed
- **Server mode** needs an HSYNC Server with an API key and a share created on
  it (the setup wizard can create it for you); **Direct mode** needs no server —
  see the
  [server getting started](https://github.com/albertsdk/hsync-server/blob/main/docs/getting-started.md)
- Cross-network **Direct mode** uses a search server; a network that filters UDP
  can pin **Compatible only (TCP)** — see
  [Choose how your devices connect](choose-connection.md)
- The folder this device keeps in sync is **Shares → Sync → Local folder**
- Raspberry Pi OS: **64-bit (arm64) only**, built
  [from source](getting-started-source.md) — there is no 32-bit version
- The **AppImage** is **Linux x86_64 only**
- The **Snap** needs `snapd` with `core24` support and is installed with
  `--classic`
- The **macOS `.dmg`** is signed ad hoc but **not notarized**: macOS needs a one-time confirmation
  (see [First launch](getting-started-macos.md#first-launch-gatekeeper))
- The **Windows** build is **x64 only** and requires Windows 10 (version 1809 or
  later) or Windows 11; it is **not** supported under Wine/CrossOver (the Qt
  runtime needs the ICU library that ships with Windows)

## Next steps

- [Your first sync](first-sync.md) — from opening the app to the first completed sync
- [A tour of the window](tour.md) — what each part of the app is
- [Setup wizard](setup-wizard.md) — configure a connection in four steps
- [Configuration](configuration.md) — the settings, page by page
- [Start, watch and stop a sync](sync-basics.md) — running and watching a sync
- [Log Labels](log-labels.md) — the action labels in the log panel
