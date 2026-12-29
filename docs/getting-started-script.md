# Getting Started — Installer script

The `install.sh` installer is the simplest way to get HSYNC Desktop running on
Linux or macOS: it downloads the self-contained bundle for your platform and
installs it under your home, exposing a `hsync-desktop` command. The bundle
already embeds the `hsync` client engine.

The installer never uses `sudo`.

## Prerequisites

- <img src="assets/os/linux.svg" alt="Linux" width="16" height="16"> <img src="assets/os/apple.svg" alt="macOS" width="16" height="16"> Linux or macOS 14 or later, x86_64 or arm64
- `curl` and `tar`
- `~/.local/bin` on your `PATH` (the installer links the command there)

## Install

### Quick install (one command, latest stable release)

```bash
curl -fsSL https://github.com/albertsdk/hsync-desktop/releases/latest/download/install.sh | bash
```

### Verified install (checksum)

To verify the download before running it:

```bash
curl -fLO "https://github.com/albertsdk/hsync-desktop/releases/latest/download/install.sh"
curl -fLO "https://github.com/albertsdk/hsync-desktop/releases/latest/download/SHA256SUMS"
sha256sum --ignore-missing -c SHA256SUMS
chmod 700 install.sh
./install.sh
```

On macOS, use `shasum -a 256 install.sh` and compare the result with the
matching line in `SHA256SUMS`.

The installer checks the downloaded archive against the release `SHA256SUMS`
(it needs `sha256sum` or `shasum`) and installs nothing when the list is missing
or the checksum differs.

The installer unpacks the app into `~/.local/share/hsync-desktop` and links the
`hsync-desktop` command into `~/.local/bin`. Run `./install.sh --help` for
`--version`, `--install-dir`, `--bin-dir` and `--dry-run` options. On Windows,
download the release `.zip` instead — see
[Standalone binary](getting-started-binary.md).

## Verify

```bash
hsync-desktop --version
```

If the command is not found, `~/.local/bin` is not on your `PATH`.

## Update and uninstall

Re-running the installer with the same directories replaces the app with the
new version. Your settings and saved passwords are stored elsewhere and are
kept:

```bash
./install.sh
```

To uninstall, remove the app directory, the command link and the Linux login
entry that **Launch at login** creates (or turn the option off in
[Preferences → General](preferences.md#general) first):

```bash
rm -rf "$HOME/.local/share/hsync-desktop" "$HOME/.local/bin/hsync-desktop"
rm -f "$HOME/.config/autostart/hsync-desktop.desktop"
```

On macOS the login entry is a LaunchAgent instead — see
[macOS](getting-started-macos.md).

## Next

- Configure Server mode or Direct mode: [The Connection settings](settings-connection.md).
- Prefer a system package? [Debian package](getting-started-deb.md).
