# The file list

The file list is the table in the middle of the main window. It shows exactly what
the sync works on, one row per file or folder, and it doubles as the way to open,
move and act on your files. What the rules keep out is not part of that list, but
you can make it visible — see [Excluded items](#excluded-items).

<img src="assets/screens/19-file-context-menu.png" alt="The right-click menu on a file row, grouped by action" width="200">

A name is never rewritten to make it fit. A file or folder whose name some
supported device cannot store — the characters `< > : " / \ | ? *`, a trailing dot
or space, a reserved name such as `CON` — is **not synchronised**: it stays on disk
and appears in the problems badge so you can rename it. The one exception is a
rename that changes only the capitalisation, which follows the destination's
spelling on a case-insensitive filesystem.

## Moving around

Above the table a path bar shows the folder you are in, one segment per level.
Click a segment to open that folder in the list, and use the arrows on its left
to go back, forward or one level up. The folder icon at the start of the bar
returns to the share root.

Right-click a segment for the folder actions, which apply to the segment under
the pointer:

| Entry | What it does |
| ----- | ------------ |
| **Open folder in file manager** | Opens that folder in your operating system's file manager |
| **Open containing folder** | Opens the folder one level above (not available at the share root) |
| **Copy Path** | Copies the absolute path, ready to paste into a terminal |

The same **Open folder in file manager** entry is in the **File** menu for the
folder you are browsing. This matters in an **empty folder**: with no rows to
select, the row menu and the row actions have nothing to act on, the list says
*This folder is empty*, and the path bar is the way to open it — for example to
drop files into it.

## Deleting a file

**Move to trash** in the right-click menu removes the entry through the app's own
trash, on every platform and without asking the operating system for anything:
one confirmation covers the whole selection, the bytes land in the device-local
store (30 days by default, *Settings → Sync*), and the removal propagates like any
other deletion. Nothing is lost by accident — **Sync → Trash…** lists what this
device removed and puts a file back, which returns it to every device at the next
sync. A row the sync is transferring at that moment is skipped: deleting it would
resurrect the file at the next cycle.

The confirmation states the outcome before anything moves: the entry disappears
here now, the other devices follow at the next sync, and the bytes stay restorable
from **Sync → Trash…** until their retention ends. When no sync is running, the
log says the same thing about the batch that was just parked — the rows vanish
immediately, so without that line nothing would explain when the removal reaches
the other devices. Deleting with the sync stopped is deliberate: the app parks the
bytes first, which a deletion made in the file manager cannot do.

With **Deletions** set to *Never delete files on this device* the action is
disabled and explains why: nothing is ever deleted here, so moving a file to the
trash would remove only the local copy while the other devices kept it — and the
next sync would bring it back. Switch the policy to *Apply deletions* to delete on
every device.

The entry is unavailable, with the reason on hover, in three other cases: a row
the sync is still working on (it would come back at the next cycle), a row
excluded by an ignore rule (it is not part of the sync), and every moment of a
**temporary share** (removals stay on this device there). **File → Move to trash**
and the **`Delete`** key refuse exactly the same selection as the right-click
menu, so the two can never disagree.

## Columns

Each row starts with an icon that carries the file type and, when the row has an
operation, its glyph: `↑` upload, `↓` download, `✕` a deleted row, `⇄` a rename.
The columns are:

| Column | Meaning |
| ------ | ------- |
| **Name** | The file or folder, with the icon above. Always shown, always first. Names appear exactly as they are on disk: spaces, punctuation, underscores and accented characters are never normalised for display. |
| **Size** | The size on disk. For a folder, the sum of the files it contains; its item count is shown in the tooltip and in the properties pane. |
| **Type** | The kind of file (hidden until you enable it). |
| **Modified** | The last modification date, in your region's date and time format: a change made today or yesterday reads "today" or "yesterday" with the time. |
| **Progress** | A thin bar with the percentage beside it while a transfer runs. A file you are sending reaches 100% only once the other device has received it. |
| **Status** | The planned action ("To upload" / "To download" / …) or the result ("Syncing", "Synced"), coloured by state; the other cells keep the normal text colour. A file whose remote copy kept changing while it was being fetched reads as a wait ("Waiting: remote copy changed"): the transfer is retried by itself, so it is not an error, and the row keeps that status until the retry runs. While no device is connected a synced file reads "Synced (last known)": it was in sync at the last check, which its tooltip dates. |
| **Time left** | The estimated time left for a running transfer, once the rate is known (hidden until you enable it; blank until the first samples arrive). |
| **Speed** | The live transfer rate (hidden until you enable it). |

**Type**, **Time left** and **Speed** are hidden by default: the icon conveys the
type and the operation, and the two live metrics only say something while a
transfer runs. Turn them on from the header menu, which lists the columns in the
order you arranged them (**Name** stays first).
You can drag a divider to resize a column, drag a header to reorder the columns,
and double-click a divider to fit a column to its content. The **Name** column
keeps a minimum width so file names stay readable: when the window is too narrow
to show it alongside the other columns, a horizontal scrollbar appears instead of
squeezing it. Widths, order and
visible columns are remembered across runs; **Reset columns** in the header menu
restores the default layout — order, visibility and fitted widths. An active sort
stays: it is a view choice, never persisted.

Files show their precise planned action, while a folder shows a neutral aggregate
("To sync") whose tooltip breaks down the mixed operations. A folder with no files
at all cannot aggregate anything, so it reports its own state instead: **Synced**
once every device holds it, **To upload** / **To download** while one side is
still missing it.

When a sync starts, the whole list of files it is going to transfer shows up as
**To download** / **To upload** right away, before the first byte moves, and each
row moves to **Syncing** (with its progress bar) when its transfer begins. The
**Pending** count in the bar reflects that list from the start instead of growing
file by file. Files changed by the live watcher of a running share appear directly
as **Syncing**, since there is no plan to wait for.

## Group status and verification

In a p2p group the serving device is the source of truth for the device roster.
The status area summarises the roster (for example **3 connected · 1 syncing**);
hovering it lists each device — by name where it has one, with a short ID when
two names collide — with its state (connected, syncing, indexing, offline, up to
date) and its current activity. The device you are running is marked *this
device* and the one serving the group is marked *serving*. A large group shows
the first devices and an "and N more" line. An idle device stays listed as
connected; a device that leaves becomes explicitly offline instead of silently
changing the total. A device reads *up to date* only when a completed comparison
found no backlog on either side; a connected link or a published index alone is
not a verdict.

A comparison can have to **wait for a device to finish preparing its file list**,
for example a device that just joined after the last comparison. When that
happens the last verified rows stay visible and the sync state in the status bar
says how many devices are still preparing (for example **Waiting for 2
devices**); its tooltip carries the full explanation and the moment the rows were
last checked, and the status area also reports how many devices have published
(for example **Devices: 2/3**). The rows are not presented as freshly verified.

The same short status-bar notice marks the other reasons the list is out of date:
another device took over the check, a device joined or left, the share changed
during a check, or the last check did not finish (the only one tinted as a
warning). The notice clears as soon as a complete check updates the list. With no
other device to compare against, the status bar simply reads **No devices**:
there is no verdict to invalidate, so no notice is added.

While bytes are moving, the table is the single progress surface: rows show the
file status, percentage, speed and time left, and the folder row aggregates its
children. A folder's percentage is the share of the current sync's work in that
folder that is done: files that were already in sync do not count, a finished
file keeps its share, and the next sync starts again from 0%. Its speed and time
left are measured over the last few seconds of the whole folder, so they stay
steady from one file to the next, even with many small files. There is no
separate activity line above the table.

## Pending items

**Pending** in the list bar lists every file that still has work to do anywhere in
the share, one row per file with its path (for example `docs/report.pdf`). The
number on the button is the share's backlog.

The list is a view of the same table: the columns, the actions and the name filter
work as usual. Double-click a row to leave the list, open that file's folder and
select it — useful for a file that has not been downloaded yet. Leaving the list
(the button again, or opening a folder) restores the folder and the rows you had
selected.

## Search

The magnifier in the list bar (or `Ctrl+F`, `Cmd+F` on macOS) searches **this
folder and everything under it**: every file whose name or path contains what
you typed is listed with its path relative to the folder, so a match three
levels down needs no drilling. Capitalisation is ignored.

The results are the same table — the columns and the actions apply — and
double-clicking a result takes you to its folder with the row selected.
Clearing the field, closing it (the magnifier again, or `Esc` while it has focus),
or opening a folder returns to the browser. The search is a view: it changes
nothing on disk and is not remembered after a restart.

## Hidden files

Files and folders whose name starts with a dot are hidden from the list. Enable
**Show hidden files** from the header menu to see them — this changes only the
list, not what is synchronised.

**Pending** and the search always include them: they answer "what work is left"
and "where is this file", so hiding an entry there would hide work that is really
going to happen.

## Excluded items

An entry an ignore rule skips is not part of the sync, so it has no row here by
default. **Show excluded items** in the header menu lists them anyway, greyed
out and marked **Excluded**, with the rule that removed them on hover:

```text
debug.log       1.2 KB   Excluded   ← Ignore rules, line 4: *.log
```

Those rows are information only: they cannot be selected, so no action can be
run on them, and they never change a folder's size, item count or status — a
folder that syncs one file and ignores three still says "1 item".

To see *everything* the rules keep out — including entries in folders you have
not opened, grouped by rule and each rule's total size — pick **What is
excluded…** in the same menu. See [Ignore files you do not want to sync](ignore-rules.md)
for how the report is laid out.

**Pending** and the search never list excluded entries: they answer what the sync
will do, and an excluded entry is not part of that.

## Not applied (one-way sync)

In a one-way sync, files that only the other side has (in **Send only**) or only
this device has (in **Receive only**) will not be transferred, so they are not
"to sync" and have no row here by default. **Show not applied items** in the
header menu lists them anyway, greyed out and marked **Not applied**, and the
summary counts them apart ("N not applied") instead of adding them to the plan.
Like excluded rows they are information only — not selectable, and they never
change a folder's size, item count or status.

The list belongs to one comparison: the next check replaces it, so an entry goes
away as soon as the file is deleted, reclassified as transferable, or no longer
reported — it never lingers as a stale "Not applied".

### Excluding a row, and taking it back

Right-click a file or folder and pick **Exclude from sync…** to stop transferring
it: HSYNC adds one anchored rule for it to the folder's `.hsyncignore` (the file
**Shared ignore rules…** edits), so nothing else with the same name is affected. Select
several rows to exclude them in one go — one rule per row.

An excluded row offers **Include in sync again…**, which removes that rule and
adds its `!` re-include: the entry goes back to being synchronised. The
confirmation always shows the exact lines first, and when the file matched a
built-in rule (`*.tmp`, `.DS_Store`) it says so — you are turning a policy off,
not just this file.

Two things are deliberately not possible from the menu:

- while a sync is **running** the entry is disabled — stop it first, so the plan
  on screen never disagrees with the rules on disk;
- an entry excluded by an **Extra ignore pattern** (Settings → Sync) or belonging
  to the sync engine (`.hsyncignore` itself, an in-progress `.part`) cannot be
  included from here, and the tooltip says where it *can* be changed.
