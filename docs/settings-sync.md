# The Sync settings

The **Sync** page holds the shared folder and how it is synchronized. It is the
same in Direct mode and in Server mode, so you fill it once.

Open it with **File → Manage shares…** (or **Manage shares…** in the tray menu), select the
share and pick the **Sync** tab: **Shares → <share> → Sync**. Any share can be
edited, active or not. Every change is stored as you make it; a run already in
progress keeps the values it started with. Every field also has a tooltip — if
you see none, turn **Show tooltips** on in
[Preferences → General](preferences.md#general).

The groups appear in this order: **Folder and Share ID**,
**Sync mode**, **What to sync** and **Trash**. Two more groups — **Timing and
intervals** and **Transfers** — appear only when **Show advanced options** is on
in the Shares window footer.

<img src="assets/screens/05-settings-sync.png" alt="Shares window, Sync tab" width="640">

## Folder and Share ID

<img src="assets/screens/05a-sync-share-path.png" alt="Shares window, Sync tab: Folder and Share ID" width="616" style="background: #f0f0f0;">

- **Share ID** — the identifier of the folder as the other devices and the
  server see it. Devices that sync the same folder must use the **same Share
  ID** (and, in Direct mode, the same group name). It is not the **share label**
  shown in the share list, which is local to this device. Leave it as it is
  unless you are creating a new share — see [Managing multiple shares](shares.md).
- **Local folder** — the folder on this computer; type it or pick it with the
  folder button beside the field. One
  folder belongs to one share, so a folder another share already uses is
  refused. See [one folder per share](shares.md#one-folder-per-share).

## Sync mode

<img src="assets/screens/05b-sync-mode.png" alt="Shares window, Sync tab: Sync mode" width="616" style="background: #f0f0f0;">

- **Sync direction** — `Keep aligned (Send & Receive)`, `Send only (to other
  devices)` or `Receive only (from other devices)`. Pick `Keep aligned` when both
  sides change files. See [Choose your sync direction](choose-sync-direction.md).
- **Deletions** — `Apply deletions` keeps this device aligned: a file deleted on
  one device is deleted on the others. `Never delete files on this device` never
  deletes here and never applies a deletion from elsewhere, so the folder only
  grows; the window shows a **Deletions kept** badge. Switching back asks for
  confirmation first — see
  [Choose what happens to deleted files](choose-deletion-policy.md).
- **Watch for changes (continuous)** — keep syncing as files change instead of
  only when you press **Start**.
- **Auto-sync on startup** — start a run when the app launches (off by
  default). A startup run that could delete local files,
  or whose plan contains deletions, stops and warns instead of running: press
  **Start** or **Compare** to review the plan.

When **Show advanced options** is on, two more rows appear here:

- **Apply changes that delete nothing** — on by default. The plan is applied
  without the confirmation dialog when it only transfers or renames files. A plan
  that deletes anything still asks, and the first plan of the installation is
  always shown; **Compare** always shows the plan too.
- **Simulation mode** — every run only shows the preview: nothing is transferred
  or deleted, and the window shows a **Simulation — no changes** badge. While it
  is on, the options that only matter when a plan is applied — **Apply changes
  that delete nothing**, the **Trash** section and the mass-deletion guard on the
  Advanced tab — are greyed out; their saved values apply again when it is off.

## What to sync

<img src="assets/screens/05e-sync-what-to-sync.png" alt="Shares window, Sync tab: What to sync" width="616" style="background: #f0f0f0;">

This group decides *which files* the folder syncs.

- **Sync only a specific subfolder** — restrict the sync to one subfolder of the
  local folder. Leave it empty to sync the whole folder.
- **Ignore on this device only** — gitignore-style patterns this computer skips,
  in addition to the folder's `.hsyncignore`. They never reach the other devices.
  Separate entries with commas.
- **Shared ignore rules…** — edit the folder's `.hsyncignore`. The file is synced
  with the folder, so every device applies its rules. The syntax and the common
  cases are in [Ignore files you do not want to sync](ignore-rules.md).

## Trash

<img src="assets/screens/05f-sync-trash.png" alt="Shares window, Sync tab: Trash" width="616" style="background: #f0f0f0;">

Whether a deletion this device applies keeps its bytes, so **Sync → Trash…** can
put them back. With **Deletions** set to *Never delete files on this device*,
this section and the mass-deletion guard on the Advanced tab are greyed out;
the saved values are kept.

- **Keep deleted files in the local trash** — on by default. With it off, an
  applied deletion removes the file for good and the plan warns that it cannot be
  undone.
- **Restore window** — how many days such a deletion stays restorable (default
  30 days, one day to ten years).
- **Trash size limit** — how much disk the trash may use in total, in GB. `Auto`
  (the default) lets the client choose a share of the disk.

## Timing and intervals

This group appears only when **Show advanced options** is on (in the Shares window).

<img src="assets/screens/05c-sync-timing.png" alt="Shares window, Sync tab: Timing & intervals" width="616" style="background: #f0f0f0;">

The defaults suit a normal desktop; change these only when a specific problem
tells you to.

- **Periodic full check** — run a complete check every N seconds (default 5
  minutes; `Disabled` stops it, any other value must be at least 20 s). A full
  check catches what a file watcher cannot see, at the cost of one scan.
- **Wait before retry** — how long to wait before retrying a failed transfer
  (minimum 5 s).
- **Wait for file to settle** — ignore a file for this long while it is still
  being written, so a half-written file is not transferred. `Auto` lets the
  app decide.
- **Maximum wait** — upper bound for the settle and timing waits (default 120 s,
  minimum 60 s).

## Transfers

This group appears only when **Show advanced options** is on (in the Shares window).

<img src="assets/screens/05d-sync-advanced.png" alt="Shares window, Sync tab: Transfers" width="616" style="background: #f0f0f0;">

- **Min free disk space** — refuse transfers that would leave less free space
  than this. `Disabled` turns the check off.
- **Max inbound file size** — refuse files larger than this.
- **Enable compression** — compress the transfer stream. Turn it off when the
  files are already compressed (photos, videos, archives) and the CPU cost is not
  worth it.

## Where to go next

- [The Connection settings](settings-connection.md) — how this device reaches
  the others.
- [Key concepts](concepts.md) — share, primary, search server, conflict copy.
- [Configuration](configuration.md) — the Shares and Preferences windows, and where settings are kept.
