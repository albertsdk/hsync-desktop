# Start, watch and stop a sync

This page covers the everyday controls: opening the app, starting a sync,
watching it, checking for changes and syncing a single folder on demand. The
settings behind these actions live in [The Sync settings](settings-sync.md).

## Start the app

```bash
hsync-desktop
```

Bundles and AppImages run the file you downloaded; from a clone, `./run.sh`
creates the virtual environment and launches the app.

Closing the window hides it to the tray and a running sync keeps going — use the
tray menu to show the window again. **Quit** stops the sync and asks for
confirmation while one is running. Without a system tray — for example GNOME
without the AppIndicator extension — the window really closes (with the same
confirmation; declining keeps it open) and the app exits. Launching the app again
brings the existing window forward.

Run `hsync-desktop --minimized` to start straight into the tray (with no tray
available it shows the window instead). Enable **Launch at login** in
**Preferences → General** to do this automatically.

## Start a sync

1. Press **Start** — the ▶ button, **Menu bar → Sync → Start**, or `F9`. While
   the sync runs, the **Stop** button takes its place.
2. A confirmation shows the plan: how many changes and how much data, the scope
   and sync direction when they are not the default, then the plan by action —
   **deletions first**, then renames, then the largest downloads and uploads.
   Deletions come with an estimated transfer time at your bandwidth limit (no
   limit, no estimate) and how long they stay restorable in the trash (30 days
   by default). A banner says so: amber while they can be restored or will be
   paused, red when the trash is off and they cannot be undone. If the plan
   would trip the mass-deletion guard, the dialog says those deletions will be
   paused. **Cancel** is the default button: only **Synchronize** applies the
   plan.
3. The sync runs until you stop it. **Stop** asks for confirmation while a run
   is in progress: transfers in flight are abandoned (a partial upload resumes
   on the next run, a partial download is fetched again). **No** leaves the run
   untouched.

<img src="assets/screens/14-preview-summary.png" alt="The plan-confirmation dialog: a summary line, a deletion warning and the plan grouped with deletions first" width="620">

The first time you start a sync, the app shows a liability disclaimer: choose
**I understand** to continue, or **Not now** to close it without starting. Check
**Don't show this message again** to stop asking; it appears again only when the
text changes.

With **Apply changes that delete nothing** (Shares → Sync, on by default) a
plan that transfers or renames files but deletes nothing is applied without the
dialog. The first plan of the installation is always shown, a plan with any
deletion still asks, and **Compare** always shows the plan.

## Restore a deleted file

**Sync → Trash…** lists the files this device deleted, newest first, with when
and how large they were. While the trash is not empty the menu item shows the
count (e.g. *Trash (3)…*). Select a file and press **Restore**: it goes back
into the folder and the next sync propagates it to every device. **Restore all**
does this for every entry; whatever cannot come back (a path that exists again,
a folder in **Receive only**, where the mirror rule would delete it again) stays in the list with its reason. **Empty trash**
deletes the stored copies for good, after a confirmation.

The dialog opens while a sync runs, and files are kept for 30 days by default.
A row marked **no stored copy** is a record without its file (for example after
a crash): it is listed so you know it existed, and Restore stays disabled.

Above the list the dialog shows how many files the share's trash holds. Its
size limit and how long files are kept are set in
[Shares → Deleted files](settings-deleted-files.md).

**Simulation mode** (Shares → Sync) turns the run into a preview: it stops at
the summary and transfers or deletes nothing. While it is on, the main window
shows a **Simulation — no changes** badge next to the connection status, the
title bar ends with **— Simulation**, and every run opens with
`--- Simulation: no changes will be applied ---` in the log. The summary
dialog's only action is **Close**.

With **Never delete files on this device** selected (Shares → Sync →
Deletions) the status bar shows a **Deletions kept** badge. Click it (or open the
share's **Sync** tab in **Shares**) to switch to **Apply deletions**; the change is confirmed first. See
[Choose what happens to deleted files](choose-deletion-policy.md).

## Compare

**Compare** answers *what would be synced?*, whether or not a sync is running:
**F5**, `Ctrl+Shift+P`, the refresh button in the action bar, **Sync →
Compare**, the tray entry, or a click on the pending-changes text in the status
bar.

**While no sync is running** the app starts a preview run:

1. The window shows **Preparing the plan…** with a progress toast and a line in
   the log.
2. The plan confirmation opens with **Close** as the default button and **Sync
   now** next to it.
3. **Close** (or `Esc`) applies nothing. **Sync now** applies the plan you just
   saw, without a new connection or comparison.

Compare goes through the same checks as Start (disclaimer, deletion risk,
keyless Direct mode warning, free disk space, server/device trust). **Start**
still shows the plan and asks for **Synchronize** first.

**While a sync is running** Compare checks the folder against the other devices
over the live connection:

- On a **secondary** device it lists the changes still pending and asks whether
  to sync them.
- On the **primary** device it only re-reads what the connected devices hold —
  the primary is the source, so it has nothing to pull — and updates the file
  list and the *are the files in sync?* label.

The app also compares on its own when it connects and when devices or files
change, so Compare is a fallback; its tooltip shows when the folder was last
compared, and reads **Checking…** while a comparison runs. Before a connection
exists the window says the comparison starts automatically once a device is
reachable, and a run with no other device reports **No devices**.

An **automatic** start (auto-sync on startup or launch at login) never opens a
dialog: it applies the plan when the plan deletes nothing — reported in the log
and, while the window sits in the tray, by a desktop notification — and stops
with a warning when the plan includes deletions, so you can review it with
Compare or Start. If the app has to ask for a password again after an
authentication failure, the next plan is shown for confirmation. In Simulation
Mode the plan is only ever shown.

## Watch progress

- The action bar shows the **share label** next to the folder icon; click it to
  open the shared folder in your file manager, and hover it to see the local
  path.
- A file you are receiving appears in the list while it is still being written,
  with its percentage and rate. Files this app serves when it is the device the
  others sync from show as sending, then turn **Synced** once the peer has them.
- If the link drops, the summary says **Offline — last known state** and the
  file rows keep their last status: the comparison is stale, not wrong. The app
  reconnects on its own. When this app is the **primary**, having no device
  connected between syncs is normal and does not switch the summary to Offline.
- The bottom-right sent/received numbers count the **distinct files** moved this
  session; the size in parentheses is the total bytes moved, repeats included.
- The **Log** panel shows the engine's own messages; the labels are in
  [Log Labels](log-labels.md).
- With **Watch for changes (continuous)** enabled, the app keeps running and
  re-syncs on changes until you stop it.

The status bar also answers **are the files in sync?** — see
[Warnings and notifications](warnings.md#is-everything-in-sync) — and shows
when the last synchronization ran and whether it worked: see
[When was the last sync?](warnings.md#when-was-the-last-sync).

The file list is described in [The file list](file-list.md), including how to
import files by dragging them into it.

Quitting the app, ending your desktop session or terminating the app stops the
sync engine with it.

## Sync one folder on demand

To sync a single folder without a full run, right-click it (or use **Sync →
Send now / Receive now**) and choose:

- **Send now** — push it to the other devices. It includes files you deleted in
  that folder, and the confirmation lists them as deletions on the other devices
  before anything runs (unless **Never delete files on this device**).
- **Receive now** — pull it from them.

Both are available only while no sync is running, and apply to that folder (for
a file, its containing folder). A toast shows progress; the result is reported
once when it ends (a summary dialog in the foreground, a desktop notification
otherwise), including "already up to date", no other device found, or the
server unreachable.

When two devices change the same file at once, the merge keeps one version and
preserves the other next to it as a conflict copy (`_conflicted_copy_`), so
nothing is lost; the log names the file. See the client's
[conflict resolution](https://github.com/albertsdk/hsync-client/blob/main/docs/internal/conflict-resolution.md).

## Keyboard shortcuts

| Shortcut | Action |
| --- | --- |
| `Ctrl+O`, `Enter` | Open the selected file or folder |
| `F2` | Rename |
| `Delete` | Move to trash |
| `Alt+Enter` | Properties |
| `Ctrl+Shift+C` | Copy path |
| `Ctrl+Alt+C` | Copy to a folder |
| `F9`, `Ctrl+Shift+S` | Start |
| `Shift+F9`, `Ctrl+.` | Stop |
| `F5`, `Ctrl+Shift+P` | Compare: show what a sync would do, without applying it |
| `Ctrl+F` | Search this folder and its subfolders by name or path (`Esc` clears and closes it) |
| `Ctrl+,` | Preferences (Settings on Windows; `Ctrl+Shift+,` for **Configure HSYNC…** on KDE Plasma) |
| `F1` | Documentation |
| `Ctrl+Q` | Quit (no shortcut on Windows, where **File → Exit** closes the app) |

On macOS `Cmd` replaces `Ctrl` (`Cmd+,` for Settings… in the application menu, `Cmd+.` to stop, `Cmd+Q`
to quit). Where the function keys control brightness and volume, use the `Cmd`
chords or hold `Fn`. The file actions follow Finder there:

| Shortcut (macOS) | Action |
| --- | --- |
| `Cmd+O`, `Cmd+Down` | Open the selected file or folder |
| `Return` | Rename |
| `Cmd+Backspace` | Move to trash |
| `Cmd+I` | Properties |

If you closed the window to the menu bar, clicking the HSYNC icon in the Dock
shows it again.

## Where to go next

- [Warnings and notifications](warnings.md) — what the prompts and badges mean.
- [The file list](file-list.md) — columns, the right-click menu, hidden files.
- [Troubleshooting](troubleshooting.md) — when a sync does not start.

## Temporary sessions

While a [temporary share](temporary-sharing.md) is active, Start/Stop, compare,
scoped Send/Receive, trash, settings and the share selector are locked. Use the
banner instead: **Invite**, **Open folder** and **End**. Stop is not a pause: it
starts the same end flow as End. If the client exits unexpectedly, the banner
offers Start to restart the same session or End.
