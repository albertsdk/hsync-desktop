# The Deleted files settings

The **Deleted files** tab says what happens to a file that a sync deletes on
this device: whether it can be restored, and when a cycle that deletes too much
is held back. Both groups are always shown.

Open it with **File → Manage shares…**, select the share and pick the **Deleted
files** tab: **Shares → <share> → Deleted files**. Every value belongs to that
share and is stored as you change it. While that share syncs the fields are
greyed out: stop its sync to change them. The groups appear in this order: **Trash** and **Deletion
protection**.

Whether deletions are applied at all is a separate choice, **Deletions** on the
[Sync tab](settings-sync.md#sync-mode); see
[Choose what happens to deleted files](choose-deletion-policy.md).

<img src="assets/screens/09d-settings-deleted-files.png" alt="Shares window, Deleted files tab" width="640">

## Trash

<img src="assets/screens/05f-sync-trash.png" alt="Shares window, Deleted files tab: Trash" width="616" style="background: #f0f0f0;">

Whether a deletion this device applies keeps its bytes, so **Sync → Trash…** can
put them back. With **Deletions** set to *Never delete files on this device*,
this section and **Deletion protection** below are greyed out;
the saved values are kept.

- **Keep deleted files in the local trash** — on by default. With it off, an
  applied deletion removes the file for good and the plan warns that it cannot be
  undone.
- **Restore window** — how many days such a deletion stays restorable (default
  30 days, one day to ten years).
- **Trash size limit** — how much disk the trash may use in total, in GB. `Auto`
  (the default) lets the client choose a share of the disk.

## Deletion protection

<img src="assets/screens/09c-advanced-deletion-protection.png" alt="Shares window, Deleted files tab: Deletion protection" width="616" style="background: #f0f0f0;">

When a cycle would delete more local files than the thresholds below, those
deletions are skipped and the main window shows a warning, so a stray delete on
one device cannot wipe the folder. A later cycle retries the deletions.

- **Hold back mass deletions** — the switch that enables the guard. With it
  off, the two thresholds below are greyed out.
- **Stop after this many deletions** — the number of deletions in one cycle that
  trips it; `0` disables this rule.
- **Max deletions percent** — the share of local files whose deletion trips it;
  `0` disables this rule.

A folder that loses **every** file it tracks is still stopped, whatever the
rules say, until you confirm; the window's ⚠ problems badge carries it (see
[Deletion protection stopped the sync](troubleshooting.md#deletion-protection-stopped-the-sync-after-a-folder-emptied)).
The guard is greyed out while **Simulation mode** is on or **Deletions** is
*Never delete files on this device*; the saved values are kept.

## Where to go next

- [Choose what happens to deleted files](choose-deletion-policy.md) — applying
  deletions or never deleting files here.
- [Sync basics](sync-basics.md) — restoring a file from **Sync → Trash…**.
- [Warnings and notifications](warnings.md) — what the deletion warnings look
  like.
- [Troubleshooting](troubleshooting.md) — when the guard trips.
