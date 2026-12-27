# Getting Started — Standalone binary

The same self-contained bundle the installer script uses, with the `hsync`
engine embedded. Download it manually when you prefer not to run a `curl | bash`
installer.

## Prerequisites

- <img src="assets/os/linux.svg" alt="Linux" width="16" height="16"> Linux **x86_64**/**aarch64**, <img src="assets/os/apple.svg" alt="macOS" width="16" height="16"> macOS 14 or later (Intel or Apple silicon), or <img src="assets/os/windows.svg" alt="Windows" width="16" height="16"> Windows
  **x86_64** on Windows 10 (version 1809 or later) or Windows 11

## Install

Download the archive for your platform from the
[latest release page](https://github.com/albertsdk/hsync-desktop/releases/latest):

```text
hsync-desktop-VERSION-linux-amd64.tar.gz
hsync-desktop-VERSION-linux-arm64.tar.gz
hsync-desktop-VERSION-darwin-amd64.tar.gz
hsync-desktop-VERSION-darwin-arm64.tar.gz
hsync-desktop-VERSION-windows-amd64.zip
```

The **latest stable** archive of each target is also available at a stable URL,
without knowing the version — replace `linux-amd64` with your target
(`linux-arm64`, `darwin-amd64`, `darwin-arm64`, `windows-amd64`):

```bash
curl -fLO "https://github.com/albertsdk/hsync-desktop/releases/latest/download/hsync-desktop-linux-amd64.tar.gz"
```

Verify it against the release `SHA256SUMS` if you wish, then extract and run it.

### Linux / macOS

```bash
tar -xzf hsync-desktop-linux-amd64.tar.gz
cd hsync-desktop-*-linux-amd64   # the folder name carries the version
./hsync-desktop
```

To get a `hsync-desktop` command on your `PATH`, move it into `~/.local/bin`:

```bash
mkdir -p "$HOME/.local/bin"
install hsync-desktop "$HOME/.local/bin/hsync-desktop"
```

> On macOS the binary is unsigned, so Gatekeeper may block the first launch.
> Clear the quarantine attribute: `xattr -dr com.apple.quarantine hsync-desktop`.
> To allow it without the Terminal, see
> [macOS → First launch](getting-started-macos.md#first-launch-gatekeeper).

### Windows

Extract the `.zip` and run `hsync-desktop.exe`. It is unsigned, so SmartScreen
warns on the first run (choose **More info → Run anyway**).

## Verify

```bash
./hsync-desktop --version
```

## Update

Download the archive for the new version and repeat the install step. Your
settings and saved passwords are stored elsewhere and are kept.

## Remove

Delete what you extracted (the archive holds a folder with `hsync-desktop`, or
`hsync-desktop.exe` on Windows), plus the `~/.local/bin/hsync-desktop` link if you
created one.

A login item created by **Launch at login** is not part of those files: turn
the option off in [Preferences → General](preferences.md#general) first, or
follow the removal step for
[macOS](getting-started-macos.md) / the
[Windows installer](getting-started-windows.md).

## Next

- Prefer the automated installer? [Installer script](getting-started-script.md).
- Prefer a system package on Debian/Ubuntu? [Debian package](getting-started-deb.md).
