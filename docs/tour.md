# A tour of the window

This page shows what you see when HSYNC Desktop is open, so the rest of the
documentation can refer to each part by name. You do not have to read it before
using the app — it is here to answer "what is that icon?".

<img src="assets/screens/01-main-window.png" alt="HSYNC Desktop main window during a sync: toolbar, path bar, file list and status bar" width="720">

## The menu bar

<img src="assets/screens/03-menu-bar.png" alt="The menu bar: File, Sync, Help" width="720">

- **File** — **New share…** and **Manage shares…**, then the actions on the selected
  file or folder (open, copy, rename, …), the application preferences and
  **Quit** (**Exit** on Windows). **Manage shares…** opens the Shares window where every share
  is edited; the [sync direction](choose-sync-direction.md) is set there, on a
  share's **Sync** tab. The preferences entry is **Preferences** (`Ctrl+,`),
  **Settings** on Windows; see [Configuration](configuration.md).
- **Settings** (KDE Plasma only) — **Configure HSYNC…** (`Ctrl+Shift+,`), the
  application preferences.
- **Sync** — start, stop and compare, **Send now** / **Receive now** for one
  selection, the **Temporary sharing** submenu and the trash of files this
  device deleted. A running temporary session adds a banner below the toolbar
  with **Invite**, **Open folder** and **End**.
- **Help** — this documentation, the [Setup wizard](setup-wizard.md), the
  project on GitHub, update checks and **About** (application information,
  credits, license, and the app and engine versions).

On macOS the application menu holds **Settings…** (`⌘,`), **About** and
**Quit**.

## The toolbar

**Start** and **Stop** share one place: the bar shows **Start** while the sync is
stopped and **Stop** while it runs. Keyboard focus follows the swap.

| Button | What it does |
| ------ | ------------ |
| ▶ **Start** | Begins syncing. A confirmation shows the plan before anything happens. |
| ■ **Stop** | Takes the place of **Start** while a sync runs and stops it; while it winds down the status shows `Stopping…` and the button stays disabled. |
| 🔄 **Compare** | Shows what a sync would do and updates the list, whether or not a sync is running. It is disabled while a comparison runs. |

With the sync stopped, **Compare** runs a preview and offers **Sync now**; with
the sync running it compares over the live connection. `F5` and `Ctrl+Shift+P`
both reach it.

## The path bar

- The **folder icon** opens the shared folder in your file manager; the **share
  name** next to it is a dropdown that switches share and offers **New share…**,
  and its tooltip shows the folder's full path.
- The **⇄** and the remote icon with the connection (here `my-group`) name the
  other side: a peer group in **Direct mode**, or the server in **Server mode**.
  If you left the group name empty, the bar shows `No group`: the peer set is
  every other device that also has no group.

The **←**, **→** and **↑** arrows below the toolbar move through sub-folders, and
the folder button returns to the shared folder's root.

## The file list

<img src="assets/screens/19-file-context-menu.png" alt="The right-click menu on a file row" width="200">

The file list shows every file the sync is working on, one row each, with the
folder tree above it. Columns are resizable and reorderable; the header menu
toggles optional columns and visibility options and can reset the layout.
**Pending** lists every file with work left anywhere in the share; the
magnifier (or `Ctrl+F`) searches the current folder and its subfolders.
Right-click a row for its actions. The full description is in
[The file list](file-list.md).

## The log panel

The **Log** panel at the bottom shows the sync engine's messages while it runs,
mixed with the app's own status lines (source `[desktop]`). Both use the same
`<timestamp> - [<pid>] [<source>] LEVEL: message` shape, in UTC. You do not
need it for normal use; it is the first place to look when something does not
work.

The panel **keeps the lines of previous runs**: a new sync opens with a
`--- Sync started ---` marker. The toolbar above the log has a **search box**, a
**clear** button, a **levels menu** (*Verbose*, *Info*, *Warnings*, *Errors*,
with a **Default levels** preset that shows everything but verbose; remembered
across sessions) and a **close** button. Right-click the panel for **Select
All**, **Copy** and **Clear log**. The labels are explained in
[Log Labels](log-labels.md). The close button turns off **Show log panel**;
turn it back on in **Preferences → General** (or use **Show log** on the
connection badge).

## The status bar

<img src="assets/screens/02-status-bar.png" alt="The status bar while files move: Transferring…, the pending counts with the amount left, and the Details button" width="720">

The bottom bar answers two questions, left to right:

- **Are we connected?** — the coloured dot and its label (`Connecting…`,
  `Connected`, `Stopping…`, …). While files move before the connection is fully
  up, the label reads `Transferring…`. With no sync running it reads `Stopped`
  with a grey dot; a red `Disconnected` means a running sync lost its link.
- **Is everything in sync?** — `All files in sync`, `2 to download · 1 to send`,
  `No devices`, `Checking…` and the other states described in
  [Warnings and notifications](warnings.md). Pending work also shows how much
  is left and, once a rate is measured, about how long it takes (`2 to download
  · 1 to send · 1.2 GB left · about 6m`). Clicking pending work compares.

On the right are the badges that explain an active behaviour — **Simulation —
no changes**, **Deletions kept** — the **⚠ problems** badge, and **Details ▾**,
which opens the share size, the primary/secondary role in Direct mode, the
group, the participating devices and the session totals (`↑ Sent` /
`↓ Received`). The bandwidth limits of [Preferences → Network](preferences.md#network)
are editable from there too.

## Closing the window and the tray

<img src="assets/screens/04-tray-menu.png" alt="The tray icon menu: the connection state, Show, Open synced folder, Start, Stop, Compare, Notifications, Shares, Preferences, Setup wizard, About and Quit" width="200">

Closing the window **does not stop a running sync**: the app keeps working from
the system-tray icon. The icon shows the state: the app icon while the devices
are linked, a yellow dot while connecting or waiting, a red dot on an error, and
grey while no sync runs (on macOS the menu-bar icon is monochrome). The menu
shows the current state and offers **Show**, **Open synced folder**, the run
controls, **Notifications** (to pause them for a while), **Manage shares…**, the
preferences entry (**Preferences**, **Settings** on Windows and macOS,
**Configure HSYNC…** on KDE Plasma), **Setup wizard…**, **About**, and **Quit** (which asks for confirmation while a sync
runs). On a desktop without a system tray, closing the window really closes the
app (and still asks before stopping a run).

## Where to go next

- [Your first sync](first-sync.md) — set up and run once, end to end.
- [Start, watch and stop a sync](sync-basics.md) — the everyday tasks.
- [Key concepts](concepts.md) — the words the app uses (share, group, primary…).
