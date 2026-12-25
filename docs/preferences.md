# Preferences

The **Preferences** window holds what belongs to the application as a whole, not
to a share: this device's name, the language and theme, how the window starts, the warnings you
dismissed, the notifications, the bandwidth caps and the detailed log output.
They apply to this installation, whatever share is active, and a share switch or
a temporary share leaves them as they are. What belongs to one share (its folder,
connection, tuning and log file) is in the [Shares window](shares.md).

The window and its menu entry are named after the platform's convention:

| Platform | Menu entry | Shortcut |
| --- | --- | --- |
| macOS | application menu → **Settings…** | `⌘,` |
| Windows | **File → Settings** | `Ctrl+,` |
| KDE Plasma | **Settings → Configure HSYNC…** | `Ctrl+Shift+,` |
| GNOME and other desktops | **File → Preferences** | `Ctrl+,` |

The tray menu has the same entry. This guide calls the window **Preferences**.
A sidebar lists four pages: **General**, **Notifications**, **Network** and
**Advanced**. Every change is stored as you make it; see
[Configuration](configuration.md#how-the-windows-work).

## General

### This device

- **Device name** — how your other devices and the administrator of the sync
  server see this device: in the device list, in notifications and among the
  trusted devices. It starts as the computer's host name; any name up to 64
  characters works, and an emptied field goes back to the name in use. The name
  is a label only: devices are told apart by their device ID, so two of them may
  share a name. A new name reaches the others from the next sync start; while a
  sync runs, the app offers to restart it. The `hsync` command line uses the
  same name.

### Appearance

<img src="assets/screens/08a-general-appearance.png" alt="Preferences, General page: Appearance" width="616" style="background: #f0f0f0;">

- **Language** — the interface language. `System default` (the default) follows
  the system locale and names the language it resolves to (for example
  `System default · Italiano`); picking a language pins it.
- **Theme** — `Light`, `Dark`, or the system option, which follows the desktop
  and updates live. The system option reads **Use system setting** on Windows,
  **Auto** on macOS and **System default** elsewhere. Every theme uses the
  desktop's accent colour and follows a change of it. On Linux the window and
  card backgrounds match the desktop's own apps: the Plasma colour scheme on
  KDE, Yaru on Ubuntu, Adwaita on other GNOME desktops.
- **Font size** — `Standard` or `Slightly reduced`, which makes every font one
  point smaller (never below 8 pt). It applies immediately.

The interface follows the desktop's fonts and text scaling; a change there is
picked up on the next launch.

### Window and startup

<img src="assets/screens/08c-general-window-startup.png" alt="Preferences, General page: Window and startup" width="616" style="background: #f0f0f0;">

- **Show tooltips** — show or hide the tooltips on the options of both
  configuration windows.
- **Show log panel** — show the log panel in the main window, where you look
  first when something does not work (see
  [Where are the logs?](troubleshooting.md#where-are-the-logs) and
  [The log panel](tour.md#the-log-panel)). Closing the panel with its own close
  icon turns this option off; turn it back on here (or use **Show log** on the
  connection badge while the panel is hidden).
- **Launch at login** — start HSYNC minimized to the tray when you log in
  (`hsync-desktop --minimized`). It only opens the app; starting a sync is the
  active share's **Auto-sync on startup** in [the Sync settings](settings-sync.md).
- **Check for updates at startup** — off by default. When on, the app asks the
  release page once a day whether a newer version exists. **Help → Check for
  updates…** works whatever the setting. When the app starts minimized to the
  tray, the check runs the first time you open the window. Nothing is downloaded
  or installed; see [Configuration → Updates](configuration.md#updates).

### Warnings

- **Reset dismissed warnings** — shows again the warnings you chose not to see
  with "Don't warn me again", such as the
  [file deletion risk](warnings.md#warnings-before-a-sync) notice, from the next
  sync on. Nothing else changes, so it asks no confirmation.

## Notifications

<img src="assets/screens/08b-general-notifications.png" alt="Preferences, Notifications page" width="616" style="background: #f0f0f0;">

- **Enable system notifications** — show desktop notifications for sync events.
  Errors and warnings always appear in the application window. On Linux they go
  through the desktop portal, so they appear even where the desktop shows no tray
  icon.
- **Notify me about** — one switch per event: **Errors**, **Warnings**,
  **Connection problems**, **Sync events**, **Devices and role changes**. They are
  greyed out while system notifications are off; the choice is kept.

See [Pausing notifications](warnings.md#pausing-notifications),
[How sync notifications are grouped](warnings.md#how-sync-notifications-are-grouped)
and [Warnings and notifications](warnings.md).

## Network

- **Upload limit** and **Download limit** — bandwidth caps of this device,
  shared by every transfer of that direction, whatever share syncs. `0`
  (**Unlimited**) uses all the bandwidth available; the unit is MB/s, counted as
  MiB/s. A change reaches a running sync at once.
- The same values are in the status bar: open **Details ▾** in the bottom-right
  corner of the main window.

A cap the installed sync engine does not support is disabled, with a tooltip
saying why.

## Advanced

- **Detailed log output** (in **Logging**) — verbose (debug-level) logging. If
  the log panel is hidden and the active share writes no log file, turning it on
  offers to show the panel. The log file itself is a share setting:
  [Shares → Advanced → Logging](settings-advanced.md#logging).

## Where to go next

- [Managing multiple shares](shares.md) — the Shares window and every share's
  settings.
- [Configuration](configuration.md) — the two windows and where settings are kept.
