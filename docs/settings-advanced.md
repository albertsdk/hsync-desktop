# The Advanced settings

The **Advanced** page collects the engine-level tuning: performance, changed parts
only, deletion protection, bandwidth, logging and the maintenance actions. It is
hidden until **Show advanced options** is on (under the Settings page list);
the same switch reveals the advanced rows and groups of the other pages.

Open it with **Settings → Advanced**. Changes apply at the next sync start. The
groups appear in this order: **Performance**, **Changed parts only**, **Deletion protection**,
**Network**, **Logging** and **Maintenance**.

<img src="assets/screens/09-settings-advanced.png" alt="Settings, Advanced page" width="640">

## Performance

<img src="assets/screens/09a-advanced-performance.png" alt="Settings, Advanced page: Performance" width="616" style="background: #f0f0f0;">

- **Auto-tune performance** — tune transfer concurrency, timeouts and retries to
  the environment. Keep it on unless you are diagnosing a specific problem.
- **Max concurrent transfers** — a hard ceiling on simultaneous file transfers.
  `Auto` uses the tuned default; set a number when a weaker device or a metered
  link cannot take it.

## Changed parts only

<img src="assets/screens/09b-advanced-changed-parts.png" alt="Settings, Advanced page: Changed parts only" width="616" style="background: #f0f0f0;">

- **Send only the parts that changed** — transfer only the changed blocks of
  large files (rsync-style) instead of the whole file. On by default; it saves
  bandwidth on big files that change a little.
- **Only for files larger than** — the minimum size that uses changed-parts
  transfer. Each connection mode keeps its own threshold; the page shows the one
  of the mode selected in **Connection**. Below it the whole file is sent,
  which is cheaper than the block comparison. Lowering a threshold is not always
  a win: with many small files the comparison costs more than it saves.

## Deletion protection

<img src="assets/screens/09c-advanced-deletion-protection.png" alt="Settings, Advanced page: Deletion protection" width="616" style="background: #f0f0f0;">

When a cycle would delete more local files than the thresholds below, those
deletions are skipped and the main window shows a warning, so a stray delete on
one device cannot wipe the folder. A later cycle retries the deletions.

- **Hold back mass deletions** — the switch that enables the guard.
- **Stop after this many deletions** — the number of deletions in one cycle that
  trips it; `0` disables this rule.
- **Max deletions percent** — the share of local files whose deletion trips it;
  `0` disables this rule.

A folder that loses **every** file it tracks is still stopped, whatever the
rules say, until you confirm; the window's ⚠ problems badge carries it (see
[Deletion protection stopped the sync](troubleshooting.md#deletion-protection-stopped-the-sync-after-a-folder-emptied)).
The guard is greyed out while **Simulation mode** is on or **Deletions** is
*Never delete files on this device*; the saved values are kept.

## Network

<img src="assets/screens/09d-advanced-network.png" alt="Settings, Advanced page: Network" width="616"  style="background: #f0f0f0;">

- **Upload limit** and **Download limit** — bandwidth caps shared by every
  transfer of that direction. `0` (**Unlimited**) uses all the bandwidth
  available; the unit is MB/s, counted as MiB/s.
- The same values are in the status bar: open **Details ▾** in the bottom-right
  corner of the main window.

## Logging

<img src="assets/screens/09e-advanced-logging.png" alt="Settings, Advanced page: Logging" width="616" style="background: #f0f0f0;">

- **Detailed log output** — verbose (debug-level) logging. If the log panel is
  hidden and no log file is set, enabling it offers to show the panel.
- **Log file** — mirror the log to a file; type the path or pick it with the
  folder button beside the field. The panel also shows the application's own
  lines (marked `[desktop]`), which the file does not contain.

The action labels the log panel can show are listed in
[Log Labels](log-labels.md).

## Maintenance

<img src="assets/screens/09f-advanced-maintenance.png" alt="Settings, Advanced page: Maintenance" width="616" style="background: #f0f0f0;">

Rare "undo/forget" operations, each with a sentence saying what it does.

- **Show the deletion-risk warning again** — the pre-flight notice about
  **Receive only** can be silenced from its own dialog. This button clears that
  acknowledgement, so the warning shows again from the next sync. See
  [Warnings before a sync](warnings.md#warnings-before-a-sync).
- **Reset sync state…** — forget this folder's sync history so the next cycle
  rebuilds it. Your files are never touched; see
  [Reset the sync state](reset-sync-state.md).

## Where to go next

- [The General settings](settings-general.md) —
  [Show advanced options](settings-general.md#show-advanced-options) and the
  preferences.
- [Warnings and notifications](warnings.md) — what the deletion warnings look
  like.
- [Troubleshooting](troubleshooting.md) — when a limit or a guard trips.
- [Configuration](configuration.md) — the four pages and where settings are kept.
