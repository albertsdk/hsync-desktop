# Getting Started — macOS (.app / .dmg)

The `.dmg` contains a standard **hsync-desktop.app** bundle with the `hsync`
engine embedded: open it and drag the app to **Applications**. There are
separate `.dmg` files for **Apple silicon (arm64)** and **Intel (amd64)**.

## Prerequisites

- <img src="assets/os/apple.svg" alt="macOS" width="16" height="16"> macOS 14 (Sonoma) or later
- The matching `.dmg`: `hsync-desktop-darwin-arm64.dmg` (Apple silicon)
  or `hsync-desktop-darwin-amd64.dmg` (Intel)

## Install

```bash
curl -fLO "https://github.com/albertsdk/hsync-desktop/releases/latest/download/hsync-desktop-darwin-arm64.dmg"
open hsync-desktop-darwin-arm64.dmg
```

Use `darwin-amd64` instead of `darwin-arm64` on an Intel Mac. The URL always
points to the **latest stable** release; to pin a version, use
`https://github.com/albertsdk/hsync-desktop/releases/download/vX.Y.Z/hsync-desktop-<version>-darwin-<arch>.dmg`.
Then drag **hsync-desktop** into the **Applications** folder shown in the window.

### Build from the checkout (alternative)

On a Mac, with the `hsync-client` engine already built as a sibling directory
(install the build dependencies first — see [Contributing](../CONTRIBUTING.md);
the app embeds the engine, so the build fails without it):

```bash
./compile.sh --target dmg
```

The `.app` is assembled under `build/macos/` and the `.dmg` is written to
`dist/macos/`.

## First launch (Gatekeeper)

The app is **not notarized**, so macOS blocks the first launch. Allow it once,
in one of these ways:

- **macOS 15 (Sequoia) or later**:
  1. Open **hsync-desktop** from **Applications** and close the warning.
  2. Open **System Settings → Privacy & Security** and scroll down to
     **Security**.
  3. Next to the message about hsync-desktop, click **Open Anyway**, then
     confirm. macOS may ask for your password.
- **macOS 14 (Sonoma)**: in **Applications**, **right-click hsync-desktop →
  Open**, then click **Open** in the dialog.
- **Any version, from the Terminal**: remove the quarantine flag:

  ```bash
  xattr -dr com.apple.quarantine /Applications/hsync-desktop.app
  ```

After that it opens normally.

## Run

Open **HSYNC** from Launchpad or Applications — it runs in the menu bar with a
tray icon. On first launch the [setup wizard](setup-wizard.md) opens and walks
you through the first share.

## Update and remove

Download the newer `.dmg` and replace the app in **Applications**. To remove it,
drag **hsync-desktop.app** to the Trash.

A login item created by **Launch at login** lives outside the app bundle, so
remove it too — turn the option off in **Settings… → General** first, or
delete the entry:

```bash
rm -f "$HOME/Library/LaunchAgents/io.hsync.desktop.plist"
```

On macOS 13 and later macOS also lists the item under **System Settings → General
→ Login Items**, where it may need to be allowed in the background; a leftover
entry keeps pointing at the deleted app until it is removed.

Your settings and saved passwords are stored outside the app as well, so they
survive an update; to start from scratch see
[Configuration → Where settings are stored](configuration.md#where-settings-are-stored).

## Next

- [Running from source](getting-started-source.md) avoids the confirmation prompt;
  the [standalone binary](getting-started-binary.md) has the same one.
