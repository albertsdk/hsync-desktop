# The file list

The file list is the table in the middle of the main window. It shows what the
sync works on, one row per file or folder, and it is where you open, move and
act on your files. What the rules keep out is not listed, but you can make it
visible — see [Excluded items](#excluded-items).

<img src="assets/screens/19-file-context-menu.png" alt="The right-click menu on a file row, grouped by action" width="200">

A file or folder whose name some supported device cannot store — the characters
`< > : " / \ | ? *`, a trailing dot or space, a reserved name such as `CON` — is
**not synchronised**: it stays on disk and appears in the problems badge so you
can rename it.

## Copying, dropping and renaming

**Copy to…** and dropping files into the list assemble each item next to its
destination and move it into place when it is complete. Replacing an existing
file or folder therefore keeps the old one until the new one is whole: a
failure or **Cancel** leaves it untouched.

- A folder or file cannot be copied onto itself, into itself or over a folder
  that contains it.
- A long copy runs in the background, with a progress overlay and **Cancel**.
- **Rename** never replaces another file or folder. Changing only the
  capitalisation of a name is allowed.

## Moving around

Above the table a path bar shows the folder you are in, one segment per level.
Click a segment to open that folder in the list, and use the arrows on its left
to go back, forward or one level up. The folder icon at the start of the bar
returns to the share root.

Right-click a segment for the folder actions, which apply to that segment:

| Entry | What it does |
| ----- | ------------ |
| **Open folder in file manager** | Opens that folder in your file manager |
| **Open containing folder** | Opens the folder one level above (not at the share root) |
| **Copy path** | Copies the absolute path, ready to paste into a terminal |

**Open folder in file manager** is also in the **File** menu for the folder you
are browsing. In an **empty folder** ("This folder is empty") there are no rows
to act on, so the path bar is the way to open it — for example to drop files
into it.

## Deleting a file

**Move to trash** in the right-click menu removes the entry through the app's own
trash on every platform. One confirmation covers the whole selection, the bytes
are kept on this device (30 days by default, **Shares → Deleted files**), and the
removal propagates like any other deletion. **Sync → Trash…** lists what this
device removed and puts a file back, which returns it to every device at the
next sync. A row the sync is transferring at that moment is skipped.

The confirmation states the outcome first: the entry disappears here now, the
other devices follow at the next sync, and the bytes stay restorable from
**Sync → Trash…** until their retention ends. Deleting with the sync stopped is
fine, and unlike a deletion made in the file manager it stays restorable.

With **Deletions** set to *Never delete files on this device* the action is
disabled: moving a file to the trash would remove only the local copy, and the
next sync would bring it back. Switch the policy to *Apply deletions* to delete
on every device.

The entry is also unavailable, with the reason on hover, for a row the sync is
still working on, a row excluded by an ignore rule, and during a **temporary
share** (removals stay on this device there). **File → Move to trash** and the
**`Delete`** key refuse exactly the same selection.

## Columns

Each row starts with an icon that shows the file type and, when the row has an
operation, its glyph: `↑` upload, `↓` download, `✕` a deleted row, `⇄` a rename.
The columns are:

| Column | Meaning |
| ------ | ------- |
| **Name** | The file or folder, with the icon above. Always shown, always first. Names appear exactly as they are on disk. |
| **Size** | The size on disk. For a folder, the sum of its files; the item count is in the tooltip and the properties pane. |
| **Type** | The kind of file (hidden until you enable it). |
| **Modified** | The last modification date, in your region's format; today's and yesterday's changes read "today" or "yesterday" with the time. |
| **Progress** | A thin bar with the percentage while a transfer runs. A file you are sending reaches 100% only once the other device has received it. |
| **Status** | The planned action ("To upload" / "To download" / …) or the result ("Downloading" / "Uploading" while it moves, then "Synced"), coloured by state; the other cells keep the normal text colour. "Awaiting confirmation" means every byte was sent and the other side is still verifying or saving the file. "Waiting: remote copy changed" means the remote copy kept changing while it was fetched; the transfer is retried by itself. While no device is connected a synced file reads "Synced (last known)"; its tooltip gives the date of the last check. |
| **Time left** | The estimated time left for a running transfer (hidden until you enable it; blank until the rate is known). |
| **Speed** | The live transfer rate (hidden until you enable it). |

**Type**, **Time left** and **Speed** are hidden by default; turn them on from
the header menu. Drag a divider to resize a column, drag a header to reorder,
and double-click a divider to fit a column to its content. Widths, order and
visible columns are remembered; **Reset columns** in the header menu restores
the default layout.

Files show their precise planned action, while a folder shows an aggregate
("To sync") whose tooltip breaks down the operations. While some of its files are
moving the folder shows the transfer, followed by "Error" if another of its files
failed. A folder with no files
reports its own state: **Synced** once every device holds it, **To upload** /
**To download** while one side is still missing it.

When a sync starts, every file it is going to transfer shows up as
**To download** / **To upload** before the first byte moves, and each row moves
to **Downloading** / **Uploading** when its transfer begins. A change picked up
between syncs has no such list: its row, even one already **Synced**, moves
straight to **Downloading** / **Uploading**.

## Group status and verification

In a p2p group the status area shows connected/known devices (for example
**3/4**). Hover it to list each device — by its
[name](preferences.md#this-device), with a short ID when two names collide — with its state (discovered, connected, syncing, indexing, offline, up
to date) and its activity. Your device is marked *this device* and the one
serving the group is marked *serving*. A large group shows the first devices
and an "and N more" line. A device reads *up to date* only when a completed
comparison found no backlog on either side.

A comparison can have to **wait for a device to finish preparing its file list**,
for example a device that just joined. The last verified rows stay visible and
the status bar says how many devices are still preparing (for example **Waiting
for 2 devices**); its tooltip has the full explanation and the time of the last
check, and the status area shows how many devices have published (for example
**Devices: 2/3**).

A similar notice appears when the list is out of date for another reason:
another device took over the check, a device joined or left, the share changed
during a check, or the last check did not finish (shown as a warning). It clears
when a complete check updates the list. With no other device to compare against,
the status bar reads **No devices**.

While bytes are moving, the table shows the status, percentage, speed and time
left of each file, and the folder row aggregates its children. A folder's
percentage is the share of the current sync's work in that folder that is done;
the next sync starts again from 0%.

When this device sends the same file to several devices, its row describes the
whole delivery:

- **Progress** is the share delivered to all of them together, and **Status**
  says how many already have the file, for example "Uploading · 1/2".
- **Speed** is the total rate towards all of them.
- **Time left** is the time until the slowest one is done. For a folder it is
  the time until the last device has everything, at the speed each one receives.

While a device has yet to start, the row goes back to **To upload** and keeps its
progress. After the next check it reads **Synced · 1/2** until the last device
fetches the file, then **Synced**. If a device fails, the row keeps showing the
transfers under way, followed by "Error". **Time left** is blank while a device
is connected but receives nothing.
If you change the file while it is being sent, the devices fetch the new version
and the row starts again. A device set to **Send only** never fetches files, so
it is not counted among the devices to reach.

## Pending items

**Pending** in the list bar lists every file that still has work to do anywhere
in the share, one row per file with its path (for example `docs/report.pdf`).
The number on the button is the share's backlog.

Double-click a row to open that file's folder and select it — useful for a file
that has not been downloaded yet. Leaving the list (the button again, or
opening a folder) restores the folder and the rows you had selected.

## Search

The magnifier in the list bar (or `Ctrl+F`, `Cmd+F` on macOS) searches **this
folder and everything under it**: every file whose name or path contains what
you typed is listed with its path relative to the folder. Capitalisation is
ignored.

Double-clicking a result takes you to its folder with the row selected.
Clearing the field, closing it (the magnifier again, or `Esc`), or opening a
folder returns to the browser.

## Hidden files

Files and folders whose name starts with a dot are hidden from the list. Enable
**Show hidden files** from the header menu to see them — this changes only the
list, not what is synchronised. **Pending** and the search always include them.

## Excluded items

An entry an ignore rule skips is not part of the sync, so it has no row here by
default. **Show excluded items** in the header menu lists them anyway, greyed
out and marked **Excluded**, with the rule that removed them on hover:

```text
debug.log       1.2 KB   Excluded   ← Ignore rules, line 4: *.log
```

Those rows are information only: they cannot be selected and they never change
a folder's size, item count or status.

To see *everything* the rules keep out — including entries in folders you have
not opened, grouped by rule and each rule's total size — pick **What is
excluded…** in the same menu. See [Ignore files you do not want to sync](ignore-rules.md)
for how the report is laid out. **Pending** and the search never list excluded
entries.

## Not applied (one-way sync)

In a one-way sync, files that only the other side has (in **Send only**) or only
this device has (in **Receive only**) are not transferred, so they have no row
by default. **Show not applied items** in the header menu lists them anyway,
greyed out and marked **Not applied**, and the summary counts them apart
("N not applied"). Like excluded rows they are information only. The list is
replaced at every check, so an entry goes away as soon as it is deleted or
becomes transferable.

### Excluding a row, and taking it back

Right-click a file or folder and pick **Exclude from sync…** to stop transferring
it: HSYNC adds one anchored rule for it to the folder's `.hsyncignore` (the file
**Folder ignore rules…** edits), so nothing else with the same name is affected.
Select several rows to exclude them in one go — one rule per row.

An excluded row offers **Include in sync again…**, which removes that rule and
adds its `!` re-include. The confirmation shows the exact lines first, and when
the file matched a built-in rule (`*.tmp`, `.DS_Store`) it says so — you are
turning a policy off, not just this file.

Two cases are not possible from the menu:

- while a sync is **running** the entry is disabled — stop it first;
- an entry excluded by **Ignore on this device only** (Shares → Sync) or
  belonging to the sync engine (`.hsyncignore` itself, an in-progress `.hsync-part`)
  cannot be included from here; the tooltip says where it can be changed.
