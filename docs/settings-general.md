# The General settings

The **General** page holds the preferences that are about the application, not
about a share: the language, the theme, the notifications and how the window
starts. They apply to this installation, not to the other devices.

Open it with **Settings → General**. The groups appear in this order:
**Appearance**, **Notifications** and **Window & startup**.

<img src="assets/screens/08-settings-general.png" alt="Settings, General page" width="640">

## Appearance

<img src="assets/screens/08a-general-appearance.png" alt="Settings, General page: Appearance" width="616" style="background: #f0f0f0;">

- **Language** — the interface language. `System default` (the default) follows
  the system locale and names the language it resolves to (for example
  `System default · Italiano`); picking a language pins it.
- **Theme** — `System default` (follows the desktop and updates live), `Light` or
  `Dark`. Every theme uses the desktop's accent colour and follows a change of it.
  On Linux the window and card backgrounds match the desktop's own apps: the
  Plasma colour scheme on KDE, Yaru on Ubuntu, Adwaita on other GNOME desktops.
- **Font size** — `Standard` or `Slightly reduced`, which makes every font one
  point smaller (never below 8 pt). It applies immediately.

The interface follows the desktop's fonts and text scaling; a change there is
picked up on the next launch.

## Notifications

<img src="assets/screens/08b-general-notifications.png" alt="Settings, General page: Notifications" width="616" style="background: #f0f0f0;">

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

## Window & startup

<img src="assets/screens/08c-general-window-startup.png" alt="Settings, General page: Window & startup" width="616" style="background: #f0f0f0;">

- **Show tooltips** — show or hide the tooltips on the settings options.
- **Show log panel** — show the log panel in the main window, where you look
  first when something does not work (see
  [Where are the logs?](troubleshooting.md#where-are-the-logs) and
  [The log panel](tour.md#the-log-panel)). Closing the panel with its own close
  icon turns this option off; turn it back on here (or use **Show log** on the
  connection badge while the panel is hidden).
- **Launch at login** — start HSYNC minimized to the tray when you log in
  (`hsync-desktop --minimized`). It only opens the app; starting a sync is
  **Auto-sync on startup** in [the Sync settings](settings-sync.md).
- **Check for updates at startup** — off by default. When on, the app asks the
  release page once a day whether a newer version exists. **Help → Check for
  updates…** works whatever the setting. When the app starts minimized to the
  tray, the check runs the first time you open the window. Nothing is downloaded
  or installed; see [Configuration → Updates](configuration.md#updates).

## Show advanced options

**Show advanced options** is not on a page: it sits under the page list on the
left of the Settings window, so it is within reach whatever page is open. It
reveals the **Advanced** page and the advanced rows and groups of the other
pages, in place. Off by default; it survives a restart.

## Where to go next

- [The Sync settings](settings-sync.md) — the folder and how it is synchronized.
- [The Advanced settings](settings-advanced.md) — performance, bandwidth and
  logging.
- [Configuration](configuration.md) — the four pages and where settings are kept.
