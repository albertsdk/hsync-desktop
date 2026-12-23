# The Advanced settings

A share's **Advanced** tab collects its engine-level tuning: performance, changed
parts only, deletion protection, its log file and the maintenance actions. It is
hidden until **Show advanced options** is on (in the Shares window footer); the
same switch reveals the advanced rows and groups of the other tabs.

Open it with **Shares → <share> → Advanced**. Every value belongs to that share.
Changes apply at the next sync start. The groups appear in this order:
**Performance**, **Changed parts only**, **Deletion protection**, **Logging** and
**Maintenance**.

The bandwidth limits and **Detailed log output** apply to the whole application:
they are in [Preferences → Network](preferences.md#network) and
[Preferences → Advanced](preferences.md#advanced).

<img src="assets/screens/09-settings-advanced.png" alt="Shares window, Advanced tab" width="640">

## Performance

<img src="assets/screens/09a-advanced-performance.png" alt="Shares window, Advanced tab: Performance" width="616" style="background: #f0f0f0;">

- **Auto-tune performance** — tune transfer concurrency, timeouts and retries to
  the environment. Keep it on unless you are diagnosing a specific problem.
- **Max concurrent transfers** — a hard ceiling on simultaneous file transfers.
  `Auto` uses the tuned default; set a number when a weaker device or a metered
  link cannot take it.

## Changed parts only

<img src="assets/screens/09b-advanced-changed-parts.png" alt="Shares window, Advanced tab: Changed parts only" width="616" style="background: #f0f0f0;">

- **Send only the parts that changed** — transfer only the changed blocks of
  large files (rsync-style) instead of the whole file. On by default; it saves
  bandwidth on big files that change a little.
- **Only for files larger than** — the minimum size that uses changed-parts
  transfer. Each connection mode keeps its own threshold; the page shows the one
  of the mode selected in **Connection**. Below it the whole file is sent,
  which is cheaper than the block comparison. Lowering a threshold is not always
  a win: with many small files the comparison costs more than it saves.

## Deletion protection

<img src="assets/screens/09c-advanced-deletion-protection.png" alt="Shares window, Advanced tab: Deletion protection" width="616" style="background: #f0f0f0;">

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

## Logging

<img src="assets/screens/09e-advanced-logging.png" alt="Shares window, Advanced tab: Logging" width="616" style="background: #f0f0f0;">

- **Log file** — mirror the log to a file; type the path or pick it with the
  folder button beside the field. The panel also shows the application's own
  lines (marked `[desktop]`), which the file does not contain.

The action labels the log panel can show are listed in
[Log Labels](log-labels.md).

## Maintenance

<img src="assets/screens/09f-advanced-maintenance.png" alt="Shares window, Advanced tab: Maintenance" width="616" style="background: #f0f0f0;">

- **Reset sync history…** — forget this share's folder sync history so the next
  cycle rebuilds it. Your files are never touched, and the Shares window stays
  open; see [Reset the sync history](reset-sync-state.md).

The deletion-risk warning silenced from its own dialog comes back with
[Preferences → General → Reset dismissed warnings](preferences.md#general).

## Where to go next

- [Managing multiple shares](shares.md) — the Shares window and its
  **Show advanced options** switch.
- [Preferences](preferences.md) — bandwidth, detailed logging and the other
  application preferences.
- [Warnings and notifications](warnings.md) — what the deletion warnings look
  like.
- [Troubleshooting](troubleshooting.md) — when a limit or a guard trips.
- [Configuration](configuration.md) — the Shares and Preferences windows, and where settings are kept.
