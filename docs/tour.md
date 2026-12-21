# A tour of the window

This page shows what you see when HSYNC Desktop is open, so the rest of the
documentation can refer to each part by name. You do not have to read it before
using the app — it is here to answer "what is that icon?".

<img src="assets/screens/01-main-window.png" alt="HSYNC Desktop main window during a sync: toolbar, path bar, file list and status bar" width="720">

## The menu bar

<img src="assets/screens/03-menu-bar.png" alt="The menu bar: File, Sync, Help" width="720">

- **File** — **New share…** creates another share, then the actions on the file
  or folder you selected (open, copy, rename, …), **Settings…** and **Quit** at
  the bottom. **Settings…** (`Ctrl+,`) opens the configuration dialog; see
  [Configuration](configuration.md). The [sync direction](choose-sync-direction.md)
  is set there, on the **Sync** page.
- **Sync** — start, stop and compare, **Send now** / **Receive now** for one
  selection, the **Temporary sharing** submenu (start/join/end) and the trash of
  the files this device deleted. A running temporary session adds a banner below
  the toolbar with **Invite**, **Open folder** and **End**.
- **Help** — this documentation, the [Setup wizard](setup-wizard.md) to re-run
  the guided setup, the project on GitHub, update checks and **About**: one
  window with the application information, the credits and the license, plus the
  app and engine versions.

On macOS the same items live in the application menu, as usual on a Mac.

## The toolbar

The two buttons on the left are the everyday controls. **Start** and **Stop**
share one place: the bar shows **Start** while the sync is stopped and **Stop**
while it runs.

| Button | What it does |
| ------ | ------------ |
| ▶ **Start** | Begins syncing. A confirmation shows the plan before anything happens. To see that plan without starting a sync, use **Sync → Compare**. It is the highlighted button, in your system's accent colour. |
| ■ **Stop** | Takes the place of **Start** while a sync runs. It stops the running sync; while it winds down the status shows `Stopping…` and the button stays disabled until the sync has exited. Keyboard focus follows the swap: if **Start** had it, **Stop** gets it, and **Start** gets it back after the stop. |
| 🔄 **Compare** | Shows what a sync would do: it compares your folder with the other devices and updates the list, whether or not a sync is running. While a comparison runs it is disabled; before a connection exists it explains that the comparison starts on its own. |

**Compare** is the one way to ask *what would be synced?* With the sync
stopped it runs a preview and offers **Sync now**; with the sync running it compares
over the live connection. `F5` and `Ctrl+Shift+P` both reach it.

## The path bar

The path bar tells you **what** you are looking at and **where it goes**:

- the **folder icon** opens the shared folder in your file manager; the **share
  name** next to it is a dropdown (chevron on its right) that switches share and
  offers **New share…**, and its tooltip shows the folder's full path here;
- the **⇄** and the remote icon with the connection (here `my-group`) name
  the other side: a peer group in **Direct mode**, or the server in **Server mode**.
  If you left the group name empty, the bar shows `No group`: the peer set is
  every other device that also has no group.

The **←**, **→** and **↑** arrows below the toolbar move through sub-folders, and
the folder button returns to the shared folder's root.

## The file list

<img src="assets/screens/19-file-context-menu.png" alt="The right-click menu on a file row" width="200">

The file list shows every file the sync is working on, one row each, with the
folder tree above it. Columns are resizable and reorderable; the header menu
toggles the optional columns and the visibility options (hidden and excluded
entries) and can reset the layout. **Pending** lists every
file with work left anywhere in the share; the magnifier (or `Ctrl+F`) searches
the current folder and its subfolders by name or path.
Right-clicking a row opens the actions for that file or folder. The full description is in
[The file list](file-list.md).

## The log panel

The **Log** panel at the bottom shows the sync engine's own messages while it
runs, interleaved with the app's own status lines (the ones whose source is
`[desktop]`: a comparison starting or ending, the plan being prepared, the
engine exiting). Both are written in the same
`<timestamp> - [<pid>] [<source>] LEVEL: message` shape, in UTC, so a single
reading covers the whole panel. You do not need it for normal use; it is the
first place to look when something does not work.

The panel **keeps the lines of previous runs**: a new sync opens with a
`--- Sync started ---` marker and appends below it, so the history of the
session stays readable. A **toolbar** above the log has a **search box** (filters the records by a plain
string, case-insensitive, with its own clear button), a **clear** button, a
**levels menu** (Chromium-style: *Verbose*, *Info*, *Warnings*, *Errors*, with a
**Default levels** preset that shows everything but verbose) and a **close**
button. The chosen levels are remembered across sessions. Right-click the panel
for **Select All**, **Copy** and **Clear Log** (which empties the buffer too). The
labels are explained in [Log Labels](log-labels.md); the close button turns off
**Show log panel**, which you can turn back on in **Settings → General** (or use
**Show log** on the connection badge while the panel is hidden).

## The status bar

<img src="assets/screens/02-status-bar.png" alt="The status bar while files move: Transferring…, the pending counts with the amount left and the estimate, and the Details button" width="720">

The bottom bar answers the two questions that matter, left to right:

- **Are we connected?** — the coloured dot and its label (`Connecting…`,
  `Connected`, `Stopping…`, …). While files are moving before the connection is
  fully up — in Direct mode a device can receive files before it joins the group's
  live channel — the label reads `Transferring…` instead of `Connecting…`.
- **Is everything in sync?** — `All files in sync`, `2 to download · 1 to send`,
  `No devices`, `Checking…` and the other states described in
  [Warnings and notifications](warnings.md). Pending work also says how much is
  left to move and, once a transfer rate is measured, about how long it takes
  (`2 to download · 1 to send · 1.2 GB left · about 6m`). While it names pending
  work, clicking it compares.

On the right it keeps the badges that explain an active behaviour —
**Simulation — no changes**, **Deletions kept** — the **⚠ problems** badge, and
**Details ▾**, which opens the rest: the share size, the primary/secondary role in
Direct mode, the group, the participating devices and the session totals
(`↑ Sent` / `↓ Received`, files and bytes). The bandwidth limits are editable
from there too (or by clicking the sent/received values).

## Closing the window and the tray

<img src="assets/screens/04-tray-menu.png" alt="The tray icon menu: the connection state, Show, Open synced folder, Start, Stop, Compare, Notifications, Settings, Setup wizard, About and Quit" width="200">

Closing the window **does not stop a running sync**: the app keeps working from
the system-tray icon. The icon itself shows the state: the app icon while the
devices are linked, a yellow dot while connecting or waiting, a red dot on an
error, and grey while no sync runs (on macOS the menu-bar icon is monochrome, as
the system asks: dimmed when idle, a ring while waiting, a solid dot on an error).
The menu names the current state and offers the everyday
shortcuts: **Show** to bring the window back, **Open synced folder** to reach the
files without restoring it, the run controls, **Notifications** to pause them for
a while, **Settings** and the **Setup wizard**, **About**, and **Quit** (which
asks for confirmation while a sync runs).
On a desktop without a system tray, closing the window really closes the app (and
still asks before stopping a run).

## Where to go next

- [Your first sync](first-sync.md) — set up and run once, end to end.
- [Start, watch and stop a sync](sync-basics.md) — the everyday tasks.
- [Key concepts](concepts.md) — the words the app uses (share, group, primary…).
