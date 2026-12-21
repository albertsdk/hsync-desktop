# The General settings

The **General** page holds the preferences that are about the application, not
about a share: the language, the theme, the notifications and how the window
starts. They apply to this installation, not to the other devices.

Open it with **Settings → General**. This page follows the page in the order the
groups appear: **Appearance**, **Notifications** and **Window & Startup**.

<img src="assets/screens/08-settings-general.png" alt="Settings, General page" width="640">

## Appearance

<img src="assets/screens/08a-general-appearance.png" alt="Settings, General page: Appearance" width="616" style="background: #f0f0f0;">

- **Language** — the interface language. `System default` (the default) follows
  the system locale and names the language it resolves to, so a fresh install
  reads `System default · Italiano` when the host speaks Italian; picking a
  language pins it, whatever the system says. When the application is started
  without a session language (at login, from an editor, in a container),
  `System default` uses the language configured for the whole computer instead
  of falling back to English.
- **Theme** — `System default` (follows the desktop and updates live), `Light` or
  `Dark`.
- **Font size** — `Standard` or `Slightly reduced`, which makes every application
  font one point smaller and never below 8 pt. It applies immediately.

The interface uses the desktop's configured UI and monospace fonts and follows
the system text scaling; a desktop font or scale change is picked up on the next
launch.

## Notifications

<img src="assets/screens/08b-general-notifications.png" alt="Settings, General page: Notifications" width="616" style="background: #f0f0f0;">

- **Enable system notifications** — show desktop notifications for sync events.
  Errors and warnings always appear in the application window; this switch only
  controls the notifications of the operating system.
- **Notify me about** — one switch per event: **Errors**, **Warnings**,
  **Connection problems**, **Sync events**, **Devices and role changes**. They are
  greyed out and inert while system notifications are off, and the choice is kept
  for when you turn them back on.

The tray menu can silence them for a while without touching these switches, and
sync activity is grouped into one notification per batch rather than one per file:
see [Pausing notifications](warnings.md#pausing-notifications) and
[How sync notifications are grouped](warnings.md#how-sync-notifications-are-grouped).

What each event looks like in the window is described in
[Warnings and notifications](warnings.md).

## Window & Startup

<img src="assets/screens/08c-general-window-startup.png" alt="Settings, General page: Window & Startup" width="616" style="background: #f0f0f0;">

- **Show tooltips** — show or hide the tooltips on the settings options. Turning
  them off does not change any value; it only hides the explanations.
- **Show log panel** — show the log panel in the main window. The panel keeps the
  last 10 000 lines, which is where you look first when something does not work
  (see [Where are the logs?](troubleshooting.md#where-are-the-logs) and
  [The log panel](tour.md#the-log-panel)). Closing the panel with its own close
  icon turns this option off; turn it back on here (or use **Show log** on the
  connection badge while the panel is hidden) to reopen it.
- **Launch at login** — start HSYNC minimized to the tray when you log in. This
  registers a per-user autostart entry that runs `hsync-desktop --minimized`, and
  turning the option off removes it. It is a desktop preference only: it opens
  the app, it does not start a sync — that is **Auto-sync on startup** in
  [the Sync settings](settings-sync.md). The entry always names the program you
  are running now: after switching installation (say, from the Snap to the
  `.deb`), the app rewrites a stale entry instead of leaving a login item that
  starts nothing.
- **Check for updates at startup** — off by default. When on, the app asks the
  release page once a day whether a newer version exists, and answers from the
  result already found on the launches in between (no extra request). **Help →
  Check for Updates…** works whatever the setting and does not delay the daily
  one. When the app was started minimized to the tray, the check runs the first
  time you open the window, never as a popup over a background start. Nothing is
  downloaded or installed: the update stays with the process your installation
  already uses.
- **Show advanced options** — reveal the **Advanced** page and the advanced rows
  and groups of the other pages (shown in place, inside their section). Turning it
  on stores the choice and leaves the window open, so the newly visible options
  are right there to set. It is off by default, so the standard view stays short;
  the choice is a preference, so it survives a restart.

## Where to go next

- [The Sync settings](settings-sync.md) — the folder and how it is synchronized.
- [The Advanced settings](settings-advanced.md) — performance, bandwidth and
  logging.
- [Configuration](configuration.md) — the four pages and where settings are kept.
