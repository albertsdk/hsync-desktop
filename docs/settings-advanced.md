# The Advanced settings

The **Advanced** page collects the engine-level tuning: performance, changed parts
only, deletion protection, bandwidth, logging and the maintenance actions. It is
hidden until **Show advanced options** is on in **General** — the same switch
reveals the advanced rows and groups of the other pages, in place, and it never
closes the window: the fields it reveals are right there to set.

Open it with **Settings → Advanced**. Changes apply at the next sync start, not
while a run is in progress. This page follows the page in the order the groups
appear: **Performance**, **Changed parts only**, **Deletion protection**,
**Network**, **Logging** and **Maintenance**.

<img src="assets/screens/09-settings-advanced.png" alt="Settings, Advanced page" width="640">

## Performance

<img src="assets/screens/09a-advanced-performance.png" alt="Settings, Advanced page: Performance" width="616" style="background: #f0f0f0;">

- **Auto-tune performance** — let the engine tune transfer concurrency, timeouts
  and retries to the environment. It is the right choice unless you are
  diagnosing a specific problem, and it is what makes the two fields below
  unnecessary in normal use.
- **Max concurrent transfers** — a hard ceiling on simultaneous file transfers.
  `Auto` uses the engine's tuned default; set a number when a weaker device or a
  metered link cannot take the tuned value.

## Changed parts only

<img src="assets/screens/09b-advanced-changed-parts.png" alt="Settings, Advanced page: Changed parts only" width="616" style="background: #f0f0f0;">

- **Send only the parts that changed** — transfer only the changed blocks of
  large files (rsync-style) instead of the whole file. It is on by default and
  saves bandwidth on big files that change a little.
- **Only for files larger than (server mode)** — the minimum size that uses
  changed-parts transfer in Server mode. Below it the whole file is sent, which is
  cheaper than the block comparison.
- **Only for files larger than (direct mode)** — the same threshold for Direct
  mode, which has its own default because peer transfers behave differently.

Lowering a threshold is not always a win: many small files make the block
comparison cost more than the transfer it saves.

## Deletion protection

<img src="assets/screens/09c-advanced-deletion-protection.png" alt="Settings, Advanced page: Deletion protection" width="616" style="background: #f0f0f0;">

When a cycle would delete more local files than the thresholds below, those
deletions are skipped and the main window shows a warning, so a stray delete on
one device cannot wipe the folder. The sync keeps running, and a later cycle
retries the deletions.

- **Hold back mass deletions** — the switch that enables the guard.
- **Stop after this many deletions** — the number of deletions in one cycle that
  trips it; `0` disables this rule.
- **Max deletions percent** — the share of local files whose deletion trips it;
  `0` disables this rule.

Set both rules to `0` to stop tripping on a count or a percentage. The folder
that loses **every** file it tracks is still stopped, whatever the rules say —
that case is settled by an explicit confirmation, not by a limit, and the
window's ⚠ problems badge carries it (see
[Deletion protection stopped the sync](troubleshooting.md#deletion-protection-stopped-the-sync-after-a-folder-emptied)).
The guard and its two rules
are greyed out when they can have no effect: while **Simulation Mode** is on (Sync
page, no plan is applied) and while **Deletions** is *Never delete files on this
device* (nothing is deleted here). Their saved values are kept.

## Network

<img src="assets/screens/09d-advanced-network.png" alt="Settings, Advanced page: Network" width="616"  style="background: #f0f0f0;">

- **Upload limit** and **Download limit** — bandwidth caps, enforced from the
  first byte and shared by every transfer of that direction. `0` (**Unlimited**)
  uses all the bandwidth available; the unit is MB/s, counted as MiB/s.
- The same values are reachable from the status bar: open **Details ▾** in the
  bottom-right corner of the main window (or click the sent/received values inside
  it). Both entry points write the same setting.

## Logging

<img src="assets/screens/09e-advanced-logging.png" alt="Settings, Advanced page: Logging" width="616" style="background: #f0f0f0;">

- **Detailed log output** — verbose (debug-level) logging. If the log panel is
  hidden and no log file is set, enabling it offers to show the panel, so the
  output has somewhere to go.
- **Log file** — mirror the log to a file. The panel keeps showing the live log
  and the file is a rotated copy of it; the panel also shows the application's own
  lines (the ones with `[desktop]` where the engine puts its device id), which the
  file does not contain, because they describe the window, not the sync.

The action labels the log panel can show are listed in
[Log Labels](log-labels.md).

## Maintenance

<img src="assets/screens/09f-advanced-maintenance.png" alt="Settings, Advanced page: Maintenance" width="616" style="background: #f0f0f0;">

Rare "undo/forget" operations. Neither is a tuning knob, so they live together
here.

- **Show the deletion-risk warning again** — the pre-flight notice about
  **Receive only** can be silenced from its own dialog, for the folder and
  settings you confirmed. This button clears that acknowledgement, so the warning
  shows again from the next sync on; nothing else changes. See
  [Warnings before a sync](warnings.md#warnings-before-a-sync).
- **Reset sync state…** — forget this folder's sync history so the next cycle
  rebuilds it. Your files are never touched; see
  [Reset the sync state](reset-sync-state.md).

## Where to go next

- [The General settings](settings-general.md) — `Show advanced options` and the
  preferences.
- [Warnings and notifications](warnings.md) — what the deletion warnings look
  like.
- [Troubleshooting](troubleshooting.md) — when a limit or a guard trips.
- [Configuration](configuration.md) — the four pages and where settings are kept.
