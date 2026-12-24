# Getting Started — Windows installer

The installer is **per-user** (no administrator rights) and adds Start Menu (and
optionally desktop) shortcuts. It embeds the `hsync` client engine.

## Prerequisites

- <img src="assets/os/windows.svg" alt="Windows" width="16" height="16"> Windows 10 (version 1809 or later) or Windows 11, **x64** — there is no ARM64 build

## Install

Download the latest installer:

[Download hsync-desktop-windows-amd64-setup.exe](https://github.com/albertsdk/hsync-desktop/releases/latest/download/hsync-desktop-windows-amd64-setup.exe)

Run it and follow the wizard (tick "Create a desktop shortcut" if you want one).
The link always points to the **latest stable** release; to pin a version, use
the [Releases page](https://github.com/albertsdk/hsync-desktop/releases). Then
launch **HSYNC** from the Start Menu (the last wizard page can launch it too).

> The installer is **unsigned**, so Windows SmartScreen warns on the first run:
> choose **More info → Run anyway**. The portable `.zip` shows the same prompt.

> **Wine/CrossOver is not supported.** The app needs the ICU library that ships
> with Windows (`icuuc.dll`), so it stops at startup with
> `Library icuuc.dll … not found`. On Linux use the native package
> instead — see [Getting Started](getting-started.md).

On first launch the [setup wizard](setup-wizard.md) opens and walks you through
the first share.

## Update and remove

Download and run the newer installer; it upgrades in place. Setup stops a running
HSYNC Desktop — including one hidden in the tray — before replacing the files, so
an in-progress transfer is interrupted without warning. To remove it, go to
**Settings → Apps → HSYNC Desktop**: the uninstaller also clears the login item
that **Launch at login** registers.

The portable `.zip` has no uninstaller: delete the extracted folder. If **Launch
at login** was enabled, turn it off first in **File → Settings → General**, or
clear its logon entry by hand — the value
`HSYNC Desktop` under
`HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Run`.

## Next

- Prefer no installation? [Standalone binary](getting-started-binary.md).
- Running from a clone? [From source](getting-started-source.md).
